import 'parts.dart';

const steering = [
  Choice(6, 'Rabbit 2', 'Fast merging rabbit, 25 ms taps'),
  Choice(1, 'Rabbit', 'Taps run across the chest'),
  Choice(2, 'Swipe', 'Buzz moves across the chest'),
  Choice(3, '2 arm', 'Buzz on the wrist to turn toward'),
  Choice(4, 'Phantom', 'Buzz felt between two motors'),
  Choice(5, 'Dynamic pan', 'Buzz position follows the stick'),
  Choice(7, '1 side', 'Pulses only on the turn side. Faster and stronger for a sharper turn'),
];
const stopButtons = [
  Choice(2, 'Front button', 'Stop is the front button. E-Stop is stick click'),
  Choice(1, 'Stick click', 'Stop is stick click. E-Stop is the front button'),
];
const speedCues = [
  Choice(2, '2 motor split', 'Lower arm twice is faster. Upper arm once is slower'),
  Choice(1, 'Split high low', 'Weak on lower arm is faster. Strong on upper arm is slower'),
  Choice(3, 'Split ramp', 'Rising on lower arm is faster. Falling on upper arm is slower'),
  Choice(4, 'Split pulse', 'Taps speeding up is faster. Taps slowing down is slower'),
];
const fallModes = [
  Choice(7, 'Ski fall, logging only', 'No alarm yet. It only records what it would have done'),
  Choice(1, 'Off', 'No fall detection'),
  Choice(3, 'Freefall', 'Alarm on weightless drop'),
  Choice(2, 'Impact', 'Alarm on a hard hit'),
  Choice(4, 'Impact then still', 'Alarm on a hit followed by no movement'),
  Choice(5, 'Spin then impact', 'Alarm on a spin and a hit'),
  Choice(6, 'Vertical drop', 'Alarm on a fast drop'),
];

String titleOf(List<Choice<int>> options, int value) =>
    options.where((o) => o.value == value).firstOrNull?.title ?? 'Unknown ($value)';
