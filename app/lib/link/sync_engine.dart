import 'dart:async';
import 'dart:typed_data';

import 'package:archive/archive.dart' show getCrc32;

import '../core/log_record.dart';
import '../core/protocol.dart';
import '../data/log_store.dart';
import 'stick_client.dart';

class SyncFailed implements Exception {
  const SyncFailed(this.percent, this.reason);
  final int percent;
  final String reason;
  @override
  String toString() => 'SyncFailed at $percent%: $reason';
}

/// Downloads every closed log file this phone does not have yet.
class SyncEngine {
  SyncEngine(this.client, this.store,
      {this.stall = const Duration(seconds: 10), this.queueWait = const Duration(minutes: 3)});

  final StickClient client;
  final LogStore store;

  /// Longest silence during a download.
  final Duration stall;

  /// Longest wait while the stick serves the other phone first.
  final Duration queueWait;

  static const _saveEvery = 24 * 1024;

  /// Returns the number of new records. [onPercent] gets 0–100.
  Future<int> run(String stickId, PhoneRole role, void Function(int percent) onPercent) async {
    var got = 0, total = 0;
    int pct() => total == 0 ? 0 : (100 * got ~/ total).clamp(0, 100);
    try {
      final needed = <StickFile>[];
      for (final f in await client.listFiles()) {
        final saved = store.find(stickId, f.id, f.size);
        if (saved.isEmpty || !f.hasFor(role) && !await _confirm(saved)) needed.add(f);
      }
      needed.sort((a, b) => a.id.compareTo(b.id)); // LogStore.saveComplete relies on this
      total = needed.fold(0, (s, f) => s + f.size);
      onPercent(0);
      var records = 0;
      for (final f in needed) {
        final before = got;
        final (bytes, crc) = await _download(stickId, f, (n) {
          got = before + n;
          onPercent(pct());
        });
        got = before + f.size;
        await store.saveComplete(stickId, f.id, bytes, crc);
        final ack = await client.confirmSaved(f.id, f.size, crc);
        if (ack == Ack.crcMismatch) {
          throw const ProtocolError('stick disagrees with the saved copy', Ack.crcMismatch);
        }
        records += f.size ~/ recordSize;
        onPercent(pct());
      }
      return records;
    } catch (e) {
      throw SyncFailed(pct(), '$e');
    }
  }

  /// Tells the stick about a file saved earlier. False if the stick's file is
  /// a different one: it reused the number after its chip was erased.
  Future<bool> _confirm(List<SavedFile> saved) async {
    for (final s in saved) {
      if (await client.confirmSaved(s.fileId, s.size, s.crc) != Ack.crcMismatch) return true;
    }
    return false;
  }

  Future<(Uint8List, int)> _download(String stick, StickFile f, void Function(int) onBytes) async {
    for (var attempt = 0;; attempt++) {
      final r = await _attempt(stick, f, onBytes);
      if (r != null) return r;
      await store.dropPartial(stick, f.id, f.size);
      if (attempt == 1) throw const ProtocolError('file failed its check twice', Ack.crcMismatch);
    }
  }

  /// Null means the whole file arrived but its checksum was wrong.
  Future<(Uint8List, int)?> _attempt(String stick, StickFile f, void Function(int) onBytes) async {
    final start = await store.partial(stick, f.id, f.size);
    final buf = BytesBuilder(copy: false)..add(start);
    var savedAt = buf.length, seq = 0;
    onBytes(buf.length);

    final frames = StreamIterator(client.logFrames);
    // Listen before asking, so the first frame cannot be missed.
    var next = frames.moveNext();
    next.ignore();
    final drop = Completer<bool>();
    final dropSub = client.transport.disconnected.listen((_) {
      if (!drop.isCompleted) drop.completeError(const ProtocolError('disconnected'));
    });
    drop.future.ignore();

    try {
      final ack = await client.startDump(f.id, buf.length);
      if (ack != Ack.ok && ack != Ack.queued) throw ProtocolError('download refused', ack);
      var wait = ack == Ack.queued ? queueWait : stall;
      while (true) {
        await Future.any([next, drop.future]).timeout(wait,
            onTimeout: () => throw const ProtocolError('stick stopped sending'));
        wait = stall;
        switch (frames.current) {
          case DumpChunk(seq: final s, :final data):
            if (s != seq) throw const ProtocolError('part of the log was missed');
            seq = (seq + 1) & 0xFFFF;
            buf.add(Uint8List.fromList(data));
            if (buf.length > f.size) throw const ProtocolError('more data than expected');
            onBytes(buf.length);
            if (buf.length - savedAt >= _saveEvery) {
              savedAt = buf.length;
              await store.savePartial(stick, f.id, f.size, buf.toBytes());
            }
          case DumpEnd(:final fileId, :final size, :final crc):
            if (fileId != f.id) throw const ProtocolError('wrong file finished');
            final bytes = buf.toBytes();
            final ok = size == f.size && bytes.length == size && getCrc32(bytes) == crc;
            return ok ? (bytes, crc) : null;
        }
        next = frames.moveNext();
        next.ignore();
      }
    } on Object {
      // Keep what arrived so the next sync continues from here.
      if (buf.length > start.length && buf.length <= f.size) {
        await store.savePartial(stick, f.id, f.size, buf.toBytes());
      }
      unawaited(client.abortDump().catchError((_) {}));
      rethrow;
    } finally {
      await dropSub.cancel();
      await frames.cancel();
    }
  }
}
