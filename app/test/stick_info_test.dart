import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:ski_guide/core/protocol.dart';

void main() {
  test('GET_INFO with and without the slot byte', () {
    const i = StickInfo(stickId: 'A3F2', name: 'Red', myRole: PhoneRole.guide, phones: [PhoneRole.skier, PhoneRole.guide]);
    final old = i.toBytes();
    expect(StickInfo.parse(old).mySlot, isNull);
    expect(StickInfo.parse(old).ownSlot, 1);
    final now = StickInfo.parse(Uint8List.fromList([...old, 0]));
    expect((now.name, now.ownSlot), ('Red', 0));
  });
}
