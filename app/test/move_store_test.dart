import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:ski_guide/data/log_store.dart';

void main() {
  late Directory dir, old, now;
  setUp(() async {
    dir = await Directory.systemTemp.createTemp('ski');
    old = Directory('${dir.path}/Documents/logs');
    now = Directory('${dir.path}/Support/logs');
  });
  tearDown(() => dir.delete(recursive: true));

  Future<void> put(Directory d, String text) async {
    await Directory('${d.path}/A3F2').create(recursive: true);
    await File('${d.path}/index.json').writeAsString(text);
    await File('${d.path}/A3F2/00001.bin').writeAsString(text);
  }

  test('logs from an earlier version move to private storage', () async {
    await put(old, 'old');
    expect((await moveStore(old, now)).path, now.path);
    expect(await File('${now.path}/A3F2/00001.bin').readAsString(), 'old');
    expect(await File('${now.path}/index.json').readAsString(), 'old');
    expect(await old.exists(), isFalse);
    expect((await moveStore(old, now)).path, now.path, reason: 'later starts');
  });

  test('a new install and an already moved store are left alone', () async {
    expect((await moveStore(old, now)).path, now.path);
    await put(now, 'now');
    await put(old, 'old');
    expect((await moveStore(old, now)).path, now.path);
    expect(await File('${now.path}/index.json').readAsString(), 'now');
    expect(await File('${old.path}/index.json').readAsString(), 'old');
  });

  test('if the move fails, the old folder stays in use', () async {
    await put(old, 'old');
    await put(now, 'x');
    await File('${now.path}/index.json').delete(); // not empty, so the rename is refused
    expect((await moveStore(old, now)).path, old.path);
    expect(await File('${old.path}/A3F2/00001.bin').readAsString(), 'old');
  });
}
