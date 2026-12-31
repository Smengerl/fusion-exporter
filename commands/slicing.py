"""Slicer settings and print notes of one part: format, checks and the parts list. No Fusion in here."""
import json
from pathlib import Path

CHOICES = {'supports': ('open', 'accepted', 'none'), 'thin_walls': ('open', 'accepted')}
FIELDS = ('filament', 'process', 'supports', 'thin_walls', 'settings', 'reason', 'notes')
START, END = '<!-- AutoExporter parts: start -->', '<!-- AutoExporter parts: end -->'
# Setting names of the Bambu Studio process profiles (OrcaSlicer uses the same ones for the common settings)
SETTING_NAMES = frozenset(Path(__file__).with_name('slicer_settings.txt').read_text(encoding='utf-8').split())


def change(old: dict, changes: dict) -> dict:
    """`old` with `changes` applied. An empty value removes a field or a setting. Raises on unknown names."""
    unknown = [key for key in changes if key not in FIELDS]
    unknown += [key for key in changes.get('settings', {}) if key not in SETTING_NAMES]
    if unknown:
        raise ValueError(f'Unknown slicer setting: {", ".join(unknown)}')
    new = {key: value for key, value in old.items() if key != 'settings'}
    settings = dict(old.get('settings', {}))
    for key, value in changes.get('settings', {}).items():
        settings[key] = str(value).strip()
    settings = {key: value for key, value in settings.items() if value}
    for key, value in changes.items():
        if key == 'settings':
            continue
        value = str(value).replace('\r\n', '\n').replace('\r', '\n').strip()
        if value and key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f'{key} must be one of {", ".join(CHOICES[key])}, not "{value}"')
        new[key] = '' if key in CHOICES and value == 'open' else value
    new = {key: value for key, value in new.items() if value}
    if settings:
        new['settings'] = settings
    return new


def _safe(text: str) -> str:
    """Keep notes from opening HTML, which could also fake the end marker."""
    return text.replace('<', '&lt;')


def _cell(text: str) -> str:
    return _safe(text).replace('|', '\\|').replace('\n', ' ')


def table(printed: list) -> str:
    """The printed parts of bom() as Markdown: one table, then notes and reason of the parts that have them."""
    lines = ['| Part | Qty | Filament | Settings other than the default |', '| --- | ---: | --- | --- |']
    texts = []
    for part in printed:
        data = part.get('slicing', {})
        settings = [f'`{key}={value}`' for key, value in data.get('settings', {}).items()]
        settings += [f'{key.replace("_", " ")}: {data[key]}' for key in ('process', 'supports', 'thin_walls')
                     if data.get(key)]
        lines.append(f'| {_cell(part["name"])} | {part["qty"]} | {_cell(data.get("filament", "–"))} | '
                     f'{_cell(", ".join(settings)) or "–"} |')
        if data.get('notes') or data.get('reason'):
            texts += ['', f'**{_safe(part["name"])}**']
            for label, key in (('', 'notes'), ('Reason for the settings: ', 'reason')):
                if data.get(key):
                    # a block quote contains whatever Markdown is in the text; two spaces keep the line break
                    quoted = _safe(label + data[key]).split('\n')
                    texts += [''] + [f'> {line}  ' if line else '>' for line in quoted]
    return '\n'.join(lines + texts)


def replace_section(document: str, section: str) -> str:
    """`document` with the text between the two marker lines replaced."""
    start, end = document.find(START), document.find(END)
    if document.count(START) != 1 or document.count(END) != 1 or end < start:
        raise ValueError(f'The parts list needs exactly these two lines, in this order: {START} and {END}')
    return document[:start + len(START)] + '\n' + section + '\n' + document[end:]


def check_parts_list(path: str):
    """Fails before anything is exported. A file that does not exist yet is created."""
    file = Path(path)
    if not file.is_absolute():
        raise ValueError(f'The path of the parts list must be absolute: {path}')
    if file.exists():
        replace_section(file.read_bytes().decode('utf-8'), '')
    elif not file.parent.is_dir():
        raise ValueError(f'No folder for the parts list: {file.parent}')


def write_parts_list(path: str, printed: list):
    file = Path(path)
    old = file.read_bytes().decode('utf-8') if file.exists() else f'{START}\n{END}\n'
    new = replace_section(old, table(printed))
    if '\r\n' in old:  # keep the line endings of the file
        new = new.replace('\r\n', '\n').replace('\n', '\r\n')
    file.write_bytes(new.encode('utf-8'))


def load(text: str) -> dict:
    """The stored attribute value. A damaged one must not break every export."""
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


# --- What the dialog shows for several parts at once ---------------------------------------------
DIFFERS = '(differs)'


def flat(data: dict) -> dict:
    """Fields and settings in one level. Setting names are prefixed: "notes" is also a slicer setting."""
    values = {key: data[key] for key in FIELDS if key != 'settings' and data.get(key)}
    values.update({f'set:{key}': value for key, value in data.get('settings', {}).items()})
    return values


def common(datas: list) -> dict:
    """What all parts have in common; DIFFERS where they do not agree."""
    flats = [flat(data) for data in datas]
    keys = {key for values in flats for key in values}
    return {key: flats[0].get(key, '') if len({values.get(key, '') for values in flats}) == 1 else DIFFERS
            for key in keys}


def edits(shown: dict, entered: dict) -> dict:
    """The changes (for change()) that turn what was shown into what was entered. Untouched values stay."""
    changes, settings = {}, {}
    for key in {*shown, *entered}:
        value = entered.get(key, '')
        if value.strip() == shown.get(key, '').strip() or value == DIFFERS:
            continue
        if key.startswith('set:'):
            settings[key[4:]] = value
        else:
            changes[key] = value
    if settings:
        changes['settings'] = settings
    return changes
