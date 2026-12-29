import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import '../core/protocol.dart';
import 'transport.dart';

class AckReply {
  const AckReply(this.code, this.payload);
  final Ack code;
  final Uint8List payload;
}

/// Sends commands to the connected stick and matches up its answers.
class StickClient {
  StickClient(this.transport, {this.timeout = const Duration(seconds: 6)}) {
    _notes = transport.notifications.listen(_onNote);
    _drops = transport.disconnected.listen((_) => _failAll());
  }

  final StickTransport transport;
  final Duration timeout;
  late final StreamSubscription<Object?> _notes, _drops;
  final _waiting = <int, List<Completer<AckReply>>>{};
  // Synchronous, so a last status such as "skiing resumed" is handled before
  // the disconnect that follows it.
  final _status = StreamController<StickStatus>.broadcast(sync: true);
  final _config = StreamController<StickConfig>.broadcast(sync: true);
  final _log = StreamController<LogFrame>.broadcast(sync: true);
  final _parts = StreamController<FileListPart>.broadcast(sync: true);

  Stream<StickStatus> get statusChanges => _status.stream;
  Stream<StickConfig> get configChanges => _config.stream;
  Stream<LogFrame> get logFrames => _log.stream;

  void _onNote((Channel, Uint8List) note) {
    final (channel, data) = note;
    try {
      switch (channel) {
        case Channel.status:
          _status.add(StickStatus.parse(data));
        case Channel.config:
          _config.add(StickConfig.parse(data));
        case Channel.logData:
          _log.add(LogFrame.parse(data));
        case Channel.command:
          if (data.length < 2) return;
          final cmd = data[0] & 0x7F;
          final reply = AckReply(Ack.from(data[1]), Uint8List.sublistView(data, 2));
          if (cmd == Cmd.listFiles && reply.code == Ack.ok) {
            _parts.add(FileListPart.parse(reply.payload));
          }
          final q = _waiting[cmd];
          if (q != null && q.isNotEmpty) q.removeAt(0).complete(reply);
      }
    } on ProtocolError catch (e) {
      if (channel == Channel.logData) _log.addError(e);
    }
  }

  void _failAll() {
    for (final q in _waiting.values) {
      for (final c in q) {
        c.completeError(const ProtocolError('disconnected'));
      }
      q.clear();
    }
  }

  Future<AckReply> _send(int cmd, Future<void> Function() write) async {
    final c = Completer<AckReply>();
    (_waiting[cmd] ??= []).add(c);
    // Attach the timeout first so an answer or a drop during the write is handled.
    final reply = c.future.timeout(timeout, onTimeout: () {
      _waiting[cmd]?.remove(c);
      throw ProtocolError('no answer to command $cmd');
    });
    reply.ignore();
    try {
      await write();
    } catch (_) {
      _waiting[cmd]?.remove(c);
      rethrow;
    }
    return reply;
  }

  /// Sends a command and returns the stick's answer, whatever it is.
  Future<AckReply> ask(Uint8List command) =>
      _send(command[0], () => transport.write(Channel.command, command));

  Future<AckReply> _must(Uint8List command, String what) async {
    final r = await ask(command);
    if (r.code != Ack.ok) throw ProtocolError('$what refused', r.code);
    return r;
  }

  Future<StickInfo> info() async =>
      StickInfo.parse((await _must(CmdWriter(Cmd.getInfo).done(), 'GET_INFO')).payload);

  Future<StickStatus> status() async => StickStatus.parse(await transport.read(Channel.status));
  Future<StickConfig> config() async => StickConfig.parse(await transport.read(Channel.config));

  Future<void> syncTime([DateTime? now]) =>
      _must(syncTimeCommand(now ?? DateTime.now()), 'SYNC_TIME');

  Future<void> setRole(PhoneRole role) =>
      _must((CmdWriter(Cmd.setRole)..u8(role.index)).done(), 'SET_ROLE');

  Future<void> setName(String name) {
    var n = name.trim();
    while (utf8.encode(n).length > 20) {
      n = String.fromCharCodes(n.runes.toList()..removeLast());
    }
    return _must((CmdWriter(Cmd.setName)..bytes(utf8.encode(n))).done(), 'SET_NAME');
  }

  Future<void> forgetPhone(int slot) =>
      _must((CmdWriter(Cmd.forgetPhone)..u8(slot)).done(), 'FORGET_PHONE');

  /// Saves settings on the stick and returns its verdict.
  Future<Ack> saveConfig(StickConfig c) async =>
      (await _send(Cmd.configWrite, () => transport.write(Channel.config, c.toBytes()))).code;

  Future<List<StickFile>> listFiles() async {
    final files = <int, StickFile>{};
    final all = Completer<void>();
    final sub = _parts.stream.listen((p) {
      for (var i = 0; i < p.files.length; i++) {
        files[p.start + i] = p.files[i];
      }
      if (files.length >= p.total && !all.isCompleted) all.complete();
    });
    try {
      await _must(CmdWriter(Cmd.listFiles).done(), 'LIST_FILES');
      await all.future.timeout(timeout, onTimeout: () => throw const ProtocolError('file list is incomplete'));
    } finally {
      await sub.cancel();
    }
    return [for (final k in files.keys.toList()..sort()) files[k]!];
  }

  Future<Ack> startDump(int fileId, int offset) async => (await ask((CmdWriter(Cmd.dumpStart)
            ..u16(fileId)
            ..u32(offset))
          .done()))
      .code;

  Future<void> abortDump() => transport.write(Channel.command, CmdWriter(Cmd.dumpAbort).done());

  /// Tells the stick this phone has saved [fileId]. The stick deletes it only
  /// if this is the skier's phone and auto-clear is on.
  Future<Ack> confirmSaved(int fileId, int size, int crc) async => (await ask((CmdWriter(Cmd.clearLogs)
            ..u16(fileId)
            ..u32(size)
            ..u32(crc))
          .done()))
      .code;

  /// Not [complete] means this phone still lacks logs, so the stick keeps them.
  Future<void> finish({required bool complete}) {
    final w = CmdWriter(Cmd.done);
    if (!complete) w.u8(1);
    return ask(w.done());
  }

  Future<void> dispose() async {
    await _notes.cancel();
    await _drops.cancel();
  }
}
