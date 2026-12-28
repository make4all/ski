import 'package:material_ui/material_ui.dart';

import '../app_model.dart';

/// The last message, kept on screen. The app announces it separately, so this
/// is not a live region: that would make VoiceOver say everything twice.
class StatusBanner extends StatelessWidget {
  const StatusBanner({super.key, required this.model});
  final AppModel model;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    return Semantics(
      container: true,
      child: Container(
        width: double.infinity,
        color: c.inverseSurface,
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        // At large text sizes a long message must not push the screen away.
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.3),
        child: SingleChildScrollView(
          child: Text(model.statusLine,
              key: const Key('status'),
              style: TextStyle(color: c.onInverseSurface, fontSize: 16, fontWeight: FontWeight.w600)),
        ),
      ),
    );
  }
}

class ScreenTitle extends StatelessWidget {
  const ScreenTitle(this.text, {super.key, this.trailing});
  final String text;
  final Widget? trailing;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.fromLTRB(4, 12, 4, 8),
        child: Row(children: [
          Expanded(
            child: Semantics(
                header: true, child: Text(text, style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w700))),
          ),
          ?trailing,
        ]),
      );
}

class SectionTitle extends StatelessWidget {
  const SectionTitle(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.fromLTRB(4, 24, 4, 8),
        child: Semantics(
            header: true, child: Text(text, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700))),
      );
}

/// A full-width button at least 64 points high.
class BigButton extends StatelessWidget {
  const BigButton({super.key, required this.label, this.detail, this.spoken, required this.onPressed, this.danger = false});
  final String label;
  final String? detail;

  /// Text for VoiceOver and Braille, when it differs from what is shown.
  final String? spoken;
  final VoidCallback? onPressed;
  final bool danger;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: SizedBox(
        width: double.infinity,
        child: FilledButton(
          onPressed: onPressed,
          style: FilledButton.styleFrom(
            minimumSize: const Size(64, 64),
            padding: const EdgeInsets.all(14),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
            backgroundColor: danger ? c.error : null,
            foregroundColor: danger ? c.onError : null,
          ),
          child: Semantics(
            label: spoken,
            excludeSemantics: spoken != null,
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              Text(label,
                  textAlign: TextAlign.center, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
              if (detail != null) Text(detail!, textAlign: TextAlign.center, style: const TextStyle(fontSize: 16)),
            ]),
          ),
        ),
      ),
    );
  }
}

/// One focus stop that opens something.
class OpenRow extends StatelessWidget {
  const OpenRow({super.key, required this.title, this.value, this.detail, required this.spoken, required this.onTap});
  final String title;
  final String? value, detail;
  final String spoken;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final dim = onTap == null ? 0.6 : 1.0;
    return Semantics(
      button: true,
      enabled: onTap != null,
      label: spoken,
      onTap: onTap,
      excludeSemantics: true,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 64),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
            child: Opacity(
              opacity: dim,
              child: Row(children: [
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Wrap(spacing: 12, children: [
                      Text(title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
                      if (value != null) Text(value!, style: const TextStyle(fontSize: 18)),
                    ]),
                    if (detail != null) Text(detail!, style: const TextStyle(fontSize: 15)),
                  ]),
                ),
                const Icon(Icons.chevron_right),
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

class SwitchRow extends StatelessWidget {
  const SwitchRow({super.key, required this.title, this.detail, this.spoken, required this.value, required this.onChanged});
  final String title;
  final String? detail, spoken;
  final bool value;
  final ValueChanged<bool>? onChanged;

  @override
  Widget build(BuildContext context) => Semantics(
        label: spoken ?? title,
        toggled: value,
        enabled: onChanged != null,
        onTap: onChanged == null ? null : () => onChanged!(!value),
        excludeSemantics: true,
        child: SwitchListTile(
          title: Text(title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
          subtitle: detail == null ? null : Text(detail!, style: const TextStyle(fontSize: 15)),
          value: value,
          onChanged: onChanged,
          contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
        ),
      );
}

class CardGroup extends StatelessWidget {
  const CardGroup({super.key, required this.children});
  final List<Widget> children;
  @override
  Widget build(BuildContext context) => Card(
        margin: const EdgeInsets.symmetric(vertical: 6),
        clipBehavior: Clip.antiAlias,
        child: Column(children: [
          for (final (i, w) in children.indexed) ...[if (i > 0) const Divider(height: 1), w],
        ]),
      );
}

/// A scrolling page. Every row is built at once, not lazily, so VoiceOver and
/// Braille can always reach all of them.
class PageBody extends StatelessWidget {
  const PageBody({super.key, required this.children});
  final List<Widget> children;
  @override
  Widget build(BuildContext context) => SizedBox.expand(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
        ),
      );
}

class Choice<T> {
  const Choice(this.value, this.title, this.detail);
  final T value;
  final String title, detail;
}

/// A full-screen list where exactly one item is selected.
Future<T?> choose<T>(BuildContext context, String title, List<Choice<T>> options, T current) =>
    Navigator.of(context).push<T>(MaterialPageRoute(
      builder: (context) => Scaffold(
        appBar: AppBar(title: Text(title)),
        body: PageBody(children: [
          CardGroup(children: [
            for (final o in options)
              Semantics(
                button: true,
                selected: o.value == current,
                inMutuallyExclusiveGroup: true,
                label: '${o.title}. ${o.detail}',
                onTap: () => Navigator.pop(context, o.value),
                excludeSemantics: true,
                child: ListTile(
                  minTileHeight: 64,
                  leading: Icon(o.value == current ? Icons.radio_button_checked : Icons.radio_button_off),
                  title: Text(o.title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
                  subtitle: Text(o.detail, style: const TextStyle(fontSize: 15)),
                  onTap: () => Navigator.pop(context, o.value),
                ),
              ),
          ]),
        ]),
      ),
    ));

Future<bool> confirm(BuildContext context, String title, String body, String yes, {bool danger = false}) async =>
    await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text(title),
        content: Text(body, style: const TextStyle(fontSize: 18)),
        actions: [
          BigButton(label: yes, danger: danger, onPressed: () => Navigator.pop(context, true)),
          BigButton(label: 'Cancel', onPressed: () => Navigator.pop(context, false)),
        ],
      ),
    ) ??
    false;

/// Returns null if cancelled.
Future<String?> askText(BuildContext context, String title, String current) {
  final c = TextEditingController(text: current);
  return showDialog<String>(
    context: context,
    builder: (context) => AlertDialog(
      scrollable: true,
      title: Text(title),
      content: TextField(
          controller: c,
          autofocus: true,
          maxLength: 20,
          decoration: const InputDecoration(labelText: 'Stick name'),
          onSubmitted: (v) => Navigator.pop(context, v)),
      actions: [
        BigButton(label: 'Save', onPressed: () => Navigator.pop(context, c.text)),
        BigButton(label: 'Cancel', onPressed: () => Navigator.pop(context)),
      ],
    ),
  );
}
