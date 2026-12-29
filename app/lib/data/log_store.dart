import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:archive/archive.dart';

import '../core/log_record.dart';
import '../core/summary.dart';

/// One downloaded stick file.
class SavedFile {
  SavedFile(this.stickId, this.fileId, this.size, this.crc, this.savedAt, {String? name, this.era = 0})
      : name = name ?? _plainName(fileId);
  final String stickId;
  final int fileId, size, crc;
  final DateTime savedAt;

  /// File name on the phone.
  final String name;

  /// Goes up when a stick starts its file and session numbers again, after its
  /// whole chip was erased. Equal numbers in different eras are unrelated.
  final int era;

  static String _plainName(int id) => '${id.toString().padLeft(5, '0')}.bin';

  Map<String, Object> toJson() =>
      {
        'stick': stickId,
        'file': fileId,
        'size': size,
        'crc': crc,
        'saved': savedAt.toIso8601String(),
        'name': name,
        'era': era,
      };
  static SavedFile fromJson(Map<String, dynamic> j) => SavedFile(j['stick'] as String, j['file'] as int,
      j['size'] as int, j['crc'] as int, DateTime.parse(j['saved'] as String),
      name: j['name'] as String?, era: j['era'] as int? ?? 0);
}

/// Logs from one stick on one local day.
class LogDay {
  LogDay(this.stickId, this.day, this.data, this.anchors, {required this.timeKnown, required this.exported, this.era = 0});
  final String stickId;

  /// See [SavedFile.era].
  final int era;

  /// `2026-12-28`
  final String day;
  final Uint8List data;
  final TimeAnchors anchors;

  /// False when the stick never got the time; [day] is then the download date.
  final bool timeKnown;
  final bool exported;

  String get key => _key(stickId, era, day);
  static String _key(String stick, int era, String day) => era == 0 ? '$stick $day' : '$stick $day #$era';
  /// Marks an export of exactly these records. Runs synced later change the length.
  String get _exportKey => '$key @${data.length}';
  int get recordCount => data.length ~/ recordSize;
  DecodedLog decode() => decodeLog(data, anchors: anchors);
}

/// Moves the store an earlier version kept in [old], and returns the folder to
/// use. The rename is all or nothing; if it fails, [old] stays in use.
Future<Directory> moveStore(Directory old, Directory now) async {
  if (await File('${now.path}/index.json').exists() || !await old.exists()) return now;
  try {
    await now.parent.create(recursive: true);
    return await old.rename(now.path);
  } on FileSystemException {
    return old;
  }
}

/// Everything the app keeps on the phone, as plain files under [root].
class LogStore {
  LogStore(this.root);

  final Directory root;
  final files = <SavedFile>[];
  final _exported = <String>{};
  Map<String, dynamic> settings = {};

  File get _index => File('${root.path}/index.json');
  File _bin(SavedFile f) => File('${root.path}/${f.stickId}/${f.name}');
  File _part(String stick, int id, int size) => File('${root.path}/$stick/$id-$size.part');

  Future<void> load() async {
    await root.create(recursive: true);
    if (!await _index.exists()) return;
    final j = jsonDecode(await _index.readAsString()) as Map<String, dynamic>;
    files.addAll((j['files'] as List).map((f) => SavedFile.fromJson(f as Map<String, dynamic>)));
    _exported.addAll((j['exported'] as List).cast());
    settings = (j['settings'] as Map).cast();
  }

  Future<void> _lastSave = Future.value();

  /// Done when every save asked for so far has finished.
  Future<void> get settled => _lastSave.catchError((_) {});

  /// Saves wait their turn: two at once would write the same temporary file.
  Future<void> saveIndex() => _lastSave = _lastSave.catchError((_) {}).then((_) => _writeIndex());

  Future<void> _writeIndex() => _replace(
      _index,
      utf8.encode(jsonEncode({
        'files': [for (final f in files) f.toJson()],
        'exported': _exported.toList(),
        'settings': settings,
      })));

  /// Writes beside the target, flushes to storage, then renames, so a crash
  /// leaves either the old file or the new one.
  static Future<void> _replace(File target, List<int> bytes) async {
    await target.parent.create(recursive: true);
    final tmp = File('${target.path}.tmp');
    await tmp.writeAsBytes(bytes, flush: true);
    await tmp.rename(target.path);
  }

  /// Saved files with this number and size, newest first. There is more than
  /// one only if the stick reused the number.
  List<SavedFile> find(String stick, int id, int size) =>
      [for (final f in files.reversed) if (f.stickId == stick && f.fileId == id && f.size == size) f];

  /// Bytes already downloaded of an interrupted file, cut to whole records.
  Future<Uint8List> partial(String stick, int id, int size) async {
    final f = _part(stick, id, size);
    if (!await f.exists()) return Uint8List(0);
    final b = await f.readAsBytes();
    if (b.length > size) return Uint8List(0);
    return Uint8List.sublistView(b, 0, b.length - b.length % recordSize);
  }

  Future<void> savePartial(String stick, int id, int size, List<int> bytes) =>
      _replace(_part(stick, id, size), bytes);

  Future<void> dropPartial(String stick, int id, int size) async {
    final f = _part(stick, id, size);
    if (await f.exists()) await f.delete();
  }

  Future<SavedFile> saveComplete(String stick, int id, Uint8List bytes, int crc) async {
    final s = await _place(stick, id, bytes.length, crc);
    await _replace(_bin(s), bytes);
    files.removeWhere((f) => f.stickId == stick && f.name == s.name);
    files.add(s);
    await saveIndex();
    await dropPartial(stick, id, bytes.length);
    return s;
  }

  /// Chooses a name that never overwrites a different log.
  Future<SavedFile> _place(String stick, int id, int size, int crc) async {
    final now = DateTime.now();
    final mine = files.where((f) => f.stickId == stick).toList();
    for (final f in mine) {
      if (f.fileId == id && f.size == size && f.crc == crc) {
        return SavedFile(stick, id, size, crc, now, name: f.name, era: f.era);
      }
    }
    var era = mine.fold(0, (e, f) => max(e, f.era));
    // Files arrive in number order, so a number that is not higher means the stick started again.
    if (mine.any((f) => f.era == era && f.fileId >= id)) era++;
    final plain = SavedFile(stick, id, size, crc, now, era: era);
    if (!mine.any((f) => f.name == plain.name) && !await _bin(plain).exists()) return plain;
    final tag = crc.toRadixString(16).padLeft(8, '0');
    return SavedFile(stick, id, size, crc, now, name: plain.name.replaceFirst('.bin', '-$tag.bin'), era: era);
  }

  /// Groups stored records by stick and by the day each session began.
  Future<List<LogDay>> days() async {
    final out = <LogDay>[];
    for (final (stick, era) in {for (final f in files) (f.stickId, f.era)}) {
      final parts = await _split(stick, era);
      for (final e in parts.days.entries) {
        final data = e.value.toBytes();
        LogDay day(bool exported) =>
            LogDay(stick, e.key.$1, data, parts.anchors, timeKnown: e.key.$2, exported: exported, era: era);
        out.add(day(_exported.contains(day(false)._exportKey)));
      }
    }
    out.sort((a, b) => b.day.compareTo(a.day));
    return out;
  }

  Future<({Map<(String, bool), BytesBuilder> days, TimeAnchors anchors, Map<int, (String, bool)> sessionDay})>
      _split(String stick, int era) async {
    final mine = files.where((f) => f.stickId == stick && f.era == era).toList()
      ..sort((a, b) => a.fileId.compareTo(b.fileId));
    final anchors = TimeAnchors();
    final loaded = <(SavedFile, List<(int?, Uint8List)>)>[];
    for (final f in mine) {
      final bin = _bin(f);
      if (!await bin.exists()) continue;
      final pieces = splitRecords(await bin.readAsBytes());
      for (final (sid, b) in pieces) {
        if (sid != null) anchors.add(RawRecord.read(ByteData.sublistView(b), 0));
      }
      loaded.add((f, pieces));
    }
    final sessionDay = <int, (String, bool)>{};
    final days = <(String, bool), BytesBuilder>{};
    for (final (f, pieces) in loaded) {
      int? last;
      for (final (sid, b) in pieces) {
        final s = sid ?? last;
        if (sid != null) {
          last = sid;
          sessionDay.putIfAbsent(sid, () {
            final ts = RawRecord.read(ByteData.sublistView(b), 0).tsMs;
            final a = anchors.nearest(sid, ts);
            return a == null ? (isoLocalDate(f.savedAt), false) : (a.dayAt(ts), true);
          });
        }
        final key = s == null ? (isoLocalDate(f.savedAt), false) : sessionDay[s]!;
        (days[key] ??= BytesBuilder(copy: false)).add(b);
      }
    }
    return (days: days, anchors: anchors, sessionDay: sessionDay);
  }

  /// Removes one day's records from the phone. File numbers are remembered so
  /// a later sync does not bring them back.
  Future<void> deleteDay(LogDay d) async {
    final split = await _split(d.stickId, d.era);
    final target = (d.day, d.timeKnown);
    for (final f in files.where((f) => f.stickId == d.stickId && f.era == d.era)) {
      final bin = _bin(f);
      if (!await bin.exists()) continue;
      final keep = BytesBuilder(copy: false);
      int? last;
      for (final (sid, b) in splitRecords(await bin.readAsBytes())) {
        last = sid ?? last;
        final day = last == null ? (isoLocalDate(f.savedAt), false) : split.sessionDay[last];
        if (day != target) keep.add(b);
      }
      if (keep.isEmpty) {
        await bin.delete();
      } else {
        await _replace(bin, keep.takeBytes());
      }
    }
    _forgetExports(d);
    await saveIndex();
  }

  void _forgetExports(LogDay d) => _exported.removeWhere((k) => k == d.key || k.startsWith('${d.key} @'));

  Future<void> markExported(LogDay d) async {
    _forgetExports(d);
    _exported.add(d._exportKey);
    await saveIndex();
  }
}

/// Splits a file into whole records, each with its session number, and any
/// damaged bytes (session null), so nothing is lost.
List<(int?, Uint8List)> splitRecords(Uint8List b) {
  final out = <(int?, Uint8List)>[];
  final v = ByteData.sublistView(b);
  var pos = 0, bad = 0;
  void flush() {
    if (pos > bad) out.add((null, Uint8List.sublistView(b, bad, pos)));
  }

  while (pos + recordSize <= b.length) {
    if (b[pos] == logMagic && b[pos + 1] == logVersion) {
      flush();
      out.add((v.getUint16(pos + 4, Endian.little), Uint8List.sublistView(b, pos, pos + recordSize)));
      pos += recordSize;
      bad = pos;
    } else {
      pos++;
    }
  }
  pos = b.length;
  flush();
  return out;
}

String isoLocalDate(DateTime t) =>
    '${t.year}-${t.month.toString().padLeft(2, '0')}-${t.day.toString().padLeft(2, '0')}';

/// Builds the export zip and returns its name and contents.
(String, Uint8List) buildExport(LogDay d, DateTime now) {
  final log = d.decode();
  final first = log.events.followedBy(log.heartbeats).map((r) => r['wall_time'] as String).firstWhere(
      (w) => w.isNotEmpty,
      orElse: () => '');
  final time = first.isEmpty ? 'no-time' : first.substring(11, 19).replaceAll(':', '');
  final a = Archive();
  void add(String name, List<int> bytes) => a.addFile(ArchiveFile.bytes(name, bytes));
  add('ski_log.bin', d.data);
  add('events.csv', utf8.encode(toCsv(eventCols, log.events)));
  add('heartbeats.csv', utf8.encode(toCsv(heartbeatCols, log.heartbeats)));
  if (log.bursts.isNotEmpty) add('imu_bursts.csv', utf8.encode(toCsv(burstCols, log.bursts)));
  add('summary.md', utf8.encode(buildSummary(log, generated: now.toIso8601String().substring(0, 19))));
  return ('ski_${d.stickId}_${d.day}_$time.zip', ZipEncoder().encodeBytes(a));
}
