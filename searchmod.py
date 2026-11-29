"""Build and install an English Deadlock shop search localization override."""
from __future__ import annotations
import argparse
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
NAME = 'citadel_gc_mod_names_english.txt'
DATA = ROOT / 'data' / 'all items.json'
LOCAL_DATA = ROOT / 'data' / 'all items.local.json'
BASE = ROOT / 'data' / NAME
TOOLTIPS = ROOT / 'data' / 'citadel_mods_english.txt'
TOOLTIP_NAME = 'citadel_mods_english.txt'
OUT = ROOT / 'dist' / NAME
REPORT = ROOT / 'dist' / 'coverage.json'
CONFIG = ROOT / 'config.local.json'
API = 'https://api.deadlock-api.com/v1/assets/items/'
UPSTREAM = ('https://raw.githubusercontent.com/SteamTracking/GameTracking-Deadlock/master/'
            'game/citadel/resource/localization/citadel_gc_mod_names/' + NAME)
UPSTREAM_TOOLTIPS = ('https://raw.githubusercontent.com/SteamTracking/GameTracking-Deadlock/master/'
                     'game/citadel/resource/localization/citadel_mods/' + TOOLTIP_NAME)
RELATIVE = Path('game/citadel/resource/localization/citadel_gc_mod_names') / NAME
ENTRY = re.compile(r'^(?P<head>[ \t]*"(?P<key>[^"\r\n]+)"[ \t]+")(?P<value>(?:\\.|[^"\\\r\n])*)(?P<tail>"[ \t]*(?://[^\r\n]*)?)(?=\r?$)', re.M)
GROUPS = ('elevated_properties', 'important_properties', 'important_properties_with_icon', 'properties')
INLINE_LABELS = {'BonusWeaponDamage':'bonus weapon damage', 'WeaponDamage':'weapon damage'}

class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)
    def handle_starttag(self, tag, attrs):
        if tag in ('br', 'p', 'div', 'li'): self.parts.append(' ')
    def handle_endtag(self, tag):
        if tag in ('p', 'div', 'li'): self.parts.append(' ')

def clean(value):
    if not isinstance(value, str): return ''
    parser = PlainText(); parser.feed(value); parser.close()
    return ' '.join(''.join(parser.parts).split())

def number(value):
    try:
        d = Decimal(str(value))
        if not d.is_finite(): return None
        return d
    except (InvalidOperation, ValueError): return None

def decimal_text(d):
    s = format(d, 'f')
    return s.rstrip('0').rstrip('.') if '.' in s else s

def property_text(prop):
    raw = prop.get('value')
    if raw is None or str(raw).strip() == '': return ''
    raw = str(raw).strip()
    # Some API values already carry a unit (e.g. 16m, 1.5m).
    match = re.fullmatch(r'([+-]?\d+(?:\.\d+)?)(.*)', raw)
    d = number(match[1]) if match else None
    if d is not None:
        disabled = number(prop.get('disable_value'))
        if d == 0 or (disabled is not None and d == disabled): return ''
        body = decimal_text(d) + match[2]
    else: body = clean(raw)
    prefix = prop.get('prefix') or ''
    if prefix == '{s:sign}':
        if not body.startswith(('+', '-')): body = '+' + body
    elif prefix and not body.startswith((prefix, '-')): body = prefix + body
    suffix = prop.get('postfix') or ''
    if suffix.strip() and not body.endswith(suffix.strip()): body += suffix
    # Respect the display spacing even when the API embeds the unit.
    elif suffix.startswith(' ') and body.endswith(suffix.strip()) and not body.endswith(suffix):
        body = body[:-len(suffix.strip())].rstrip() + suffix
    return body

def decode_localization(raw, require_search=True):
    if raw.startswith(b'\xef\xbb\xbf'): encoding = 'utf-8-sig'
    elif raw.startswith((b'\xff\xfe', b'\xfe\xff')): encoding = 'utf-16-le' if raw.startswith(b'\xff\xfe') else 'utf-16-be'
    else: encoding = 'utf-8'
    # Explicit endian encodings keep the BOM as a character, preserving it on output.
    text = raw.decode(encoding)
    if not re.search(r'"Language"\s+"English"', text, re.I) or '"Tokens"' not in text: raise ValueError('Not an English localization file')
    if require_search and not any(m['key'].startswith('upgrade_') and m['key'].endswith('_search') for m in ENTRY.finditer(text)):
        raise ValueError('No upgrade search entries found')
    return text, encoding

def unescape(s):
    return re.sub(r'\\(["\\])', r'\1', s)

def escape(s):
    return s.replace('\\', '\\\\').replace('"', '\\"')

def index_records(records):
    if not isinstance(records, list): raise ValueError('API must return a list')
    result = {}
    for r in records:
        if not isinstance(r, dict): raise ValueError('Invalid API record')
        if r.get('type') != 'upgrade': continue
        key = r.get('class_name')
        if not key or key in result or not isinstance(r.get('properties'), dict) or not isinstance(r.get('tooltip_sections'), list):
            raise ValueError(f'Invalid or duplicate upgrade record: {key}')
        result[key] = r
    if not result: raise ValueError('No upgrade records in API response')
    return result

def render(record, records, reverse, names, tooltip_entries=None):
    parts, issues = [], []
    def add(s):
        s = clean(s)
        if s and s not in parts: parts.append(s)
    def name(key):
        return names.get(key) or records.get(key, {}).get('name') or ''
    add(record.get('name')); add(str(record['cost']) if record.get('cost') is not None else '')
    props = record['properties']; seen = set(); status = {}
    for section in record['tooltip_sections']:
        for attr in section.get('section_attributes') or []:
            for icon in attr.get('important_properties_with_icon') or []:
                if isinstance(icon, dict): status[icon.get('name')] = icon.get('localized_name')
    def stat(key):
        if isinstance(key, dict):
            add(key.get('localized_name')); key = key.get('name')
        if not isinstance(key, str) or key in seen: return
        seen.add(key)
        if key in status: add(status[key])
        p = props.get(key)
        if not p:
            if key not in status: issues.append('Missing property: ' + key)
            return
        value = property_text(p)
        if not value: return
        if key == 'AbilityCooldown':
            add(value); return
        labels = list(dict.fromkeys(clean(p.get(k)) for k in ('label', 'postvalue_label') if clean(p.get(k))))
        if not labels and tooltip_entries:
            labels = list(dict.fromkeys(clean(tooltip_entries.get((key + '_' + k).casefold()))
                                        for k in ('label', 'postvalue_label')
                                        if clean(tooltip_entries.get((key + '_' + k).casefold()))))
        if not labels and record['class_name'] == 'upgrade_personal_rejuvenator' and key == 'RespawnDelay':
            labels = ['Respawn Delay']
        if not labels:
            # Unlabelled manifest entries cannot be proven to be visible.
            if key not in status: issues.append('Unlabelled property: ' + key)
            return
        for label in labels: add(value + ' ' + label)
    for section in record['tooltip_sections']:
        kind = section.get('section_type')
        if kind in ('active', 'passive'): add(kind.capitalize())
        attrs = section.get('section_attributes') or []
        if kind in ('active', 'passive') and any('AbilityCooldown' in (a.get('properties') or []) for a in attrs):
            # The cooldown badge is displayed before the effect text.
            add(property_text(props.get('AbilityCooldown', {})))
        for attr in attrs:
            add(attr.get('loc_string'))
            for group in GROUPS:
                for key in attr.get(group) or []: stat(key)
    # Include any extra localized descriptions not already in the manifest.
    for key, desc in sorted((record.get('description') or {}).items()):
        if key in ('active', 'passive') and clean(desc): add(key.capitalize())
        add(desc)
    # Fallback for API properties explicitly marked as tooltip data.
    for key, prop in sorted(props.items()):
        if prop.get('tooltip_section'): stat(key)
    cd = property_text(props.get('AbilityCooldown', {}))
    if cd and (record.get('is_active_item') or 'AbilityCooldown' in seen): add(cd)
    for heading, keys in [('Upgrades From:', record.get('component_items') or []), ('Upgrades To:', reverse.get(record['class_name'], []))]:
        related = []
        for key in keys:
            n = name(key)
            if n: related.append(n)
            else: issues.append('Missing related item: ' + key)
        if related: add(heading + ' ' + ' '.join(related))
    for part in parts:
        if re.search(r'\{[^{}]+\}', part): issues.append('Unresolved template: ' + part)
    return ' '.join(parts), sorted(set(issues))

def generate(raw, rows, tooltip_raw=None):
    text, encoding = decode_localization(raw)
    records = index_records(rows)
    entries = {m['key']: unescape(m['value']) for m in ENTRY.finditer(text)}
    tooltip_entries = {}
    if tooltip_raw is not None:
        tooltip_text, _ = decode_localization(tooltip_raw, require_search=False)
        for match in ENTRY.finditer(tooltip_text):
            key = match['key'].casefold()
            value = unescape(match['value'])
            if key in tooltip_entries and tooltip_entries[key] != value:
                raise ValueError(f'Conflicting tooltip localization key: {match["key"]}')
            tooltip_entries[key] = value
    names = {k:v for k,v in entries.items() if not k.endswith('_search')}
    reverse = defaultdict(list)
    for key, r in sorted(records.items()):
        if r.get('shopable') and not r.get('disabled'):
            for component in r.get('component_items') or []: reverse[component].append(key)
    report = {'api_upgrade_records':len(records), 'matched':[], 'unmatched':[], 'fallback':[],
              'missing_search_keys':[], 'issues':{}}
    def replace(m):
        key = m['key']
        if not (key.startswith('upgrade_') and key.endswith('_search')): return m[0]
        ident = key[:-7]
        record = records.get(ident)
        if ident not in records:
            report['unmatched'].append(ident)
            desc = tooltip_entries.get((ident + '_desc').casefold())
            if not desc: return m[0]
            placeholders = re.findall(r'\{[^{}]+\}', desc)
            def inline_label(match):
                inline = re.fullmatch(r"\{g:citadel_inline_attribute:'([^']+)'\}", match[0])
                return INLINE_LABELS.get(inline[1], '') if inline else ''
            extra = clean(re.sub(r'\{[^{}]+\}', inline_label, desc))
            if not extra: return m[0]
            report['fallback'].append(ident)
            report['issues'][ident] = ['No API item definition; tooltip values unavailable'] + [
                'Unresolved template: ' + placeholder for placeholder in sorted(set(placeholders))]
            return m['head'] + escape(unescape(m['value']) + ' ' + extra) + m['tail']
        extra, issues = render(record, records, reverse, names, tooltip_entries)
        original = unescape(m['value'])
        if issues: report['issues'][ident] = issues
        report['matched'].append(ident)
        name = clean(record.get('name'))
        if name and name.casefold() in original.casefold() and extra.startswith(name + ' '):
            extra = extra[len(name)+1:]
        value = original + (' ' + extra if extra else '')
        return m['head'] + escape(value) + m['tail']
    expanded = ENTRY.sub(replace,text)
    report['missing_search_keys'] = sorted(k for k,r in records.items() if r.get('shopable') and
                                           not r.get('disabled') and k+'_search' not in entries)
    if not report['matched']: raise ValueError('No matching item search keys')
    return expanded.encode(encoding), report

def json_bytes(obj): return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode('utf-8')
def digest(b): return hashlib.sha256(b).hexdigest()
def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == content: return
    fd, temp = tempfile.mkstemp(prefix='.'+path.name+'.', dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f: f.write(content)
        if path.exists(): os.chmod(temp, path.stat().st_mode & 0o777)
        os.replace(temp,path)
    finally:
        if os.path.exists(temp): os.unlink(temp)

def download(url):
    with urlopen(Request(url, headers={'User-Agent':'DeadlockFullSearch/1.0','Accept-Language':'en'}), timeout=90) as response:
        content = response.read(64*1024*1024+1)
    if len(content)>64*1024*1024: raise ValueError('Download too large')
    return content

def validate_refresh(old_rows, rows, report):
    old = index_records(old_rows)
    new = index_records(rows)
    if len(new) < len(old)*0.75 or len(report['matched']) < len(old)*0.4:
        raise ValueError('Unexpectedly incomplete upstream snapshot; refusing refresh')

def build(refresh=False):
    raw = download(UPSTREAM) if refresh else BASE.read_bytes()
    rows = json.loads(download(API) if refresh else DATA.read_bytes())
    tooltip_raw = download(UPSTREAM_TOOLTIPS) if refresh else TOOLTIPS.read_bytes()
    result, report = generate(raw,rows,tooltip_raw)
    if refresh:
        validate_refresh(json.loads(DATA.read_bytes()),rows,report)
        # Canonicalize only on a real semantic change, ignoring ordering of records.
        sort_rows = lambda rs: sorted(rs, key=lambda x:(x.get('type',''),x.get('class_name',''),x.get('id',0)))
        if sort_rows(rows) != sort_rows(json.loads(DATA.read_bytes())): atomic(DATA,json_bytes(sort_rows(rows)))
        atomic(BASE,raw)
        atomic(TOOLTIPS,tooltip_raw)
    atomic(OUT,result); atomic(REPORT,json_bytes(report))
    summary(report)

def summary(report):
    print(f"Expanded {len(report['matched'])} item search keys; {len(report['unmatched'])} unmatched; {len(report['missing_search_keys'])} shopable items lack search keys.")
    if report['issues']: print(f"Unresolved tooltip details for {len(report['issues'])} items; see coverage report when building.")
    if report['fallback']: print('Description-only fallbacks (API data still missing):', ', '.join(report['fallback']))
    if report['unmatched']: print('Unmatched:', ', '.join(report['unmatched']))

def config():
    if not CONFIG.exists(): raise ValueError('Run setup first: python searchmod.py setup')
    return json.loads(CONFIG.read_bytes())

def backup_for(target): return target.with_name(target.stem+'_backup'+target.suffix)

def setup(path=None):
    if path is None:
        if sys.platform.startswith('linux'):
            default = Path.home() / '.steam/steam/steamapps/common/Deadlock' / RELATIVE
        else:
            default = Path(os.environ.get('ProgramFiles(x86)',r'C:\Program Files (x86)')) / 'Steam/steamapps/common/Deadlock' / RELATIVE
        path = input(f'Localization file or Deadlock installation folder [{default}]: ').strip().strip('"') or str(default)
    target = Path(path).expanduser().resolve()
    if target.is_dir(): target = target / RELATIVE
    if target.name != NAME or not target.is_file(): raise ValueError(f'Expected an existing {NAME}: {target}')
    decode_localization(target.read_bytes())
    if CONFIG.exists() and config().get('localization_path') == str(target):
        print('Already configured:', target); return
    atomic(CONFIG,json_bytes({'localization_path':str(target),'last_applied_sha256':None,'items_file':str(DATA.relative_to(ROOT)),'api_url':API}))
    print('Configured:', target)

def install(dry=False, new_baseline=False, fresh_rows=None):
    cfg = config(); target = Path(cfg['localization_path']); backup = backup_for(target)
    current = target.read_bytes(); baseline = current
    if backup.exists():
        original = backup.read_bytes()
        if current == original or digest(current) == cfg.get('last_applied_sha256') or current == OUT.read_bytes(): baseline = original
        elif new_baseline or current == BASE.read_bytes(): baseline = current
        else: raise ValueError('File differs from backup and last installed output. If Steam replaced it with a clean file, rerun install --new-baseline; otherwise restore first.')
    elif current == OUT.read_bytes() or digest(current) == cfg.get('last_applied_sha256'):
        raise ValueError('Installed output detected but original backup missing. Restore a clean file via Steam first.')
    tooltip_path = target.parent.parent / 'citadel_mods' / TOOLTIP_NAME
    if tooltip_path.is_file():
        tooltip_raw = tooltip_path.read_bytes()
    else:
        print('Warning: local tooltip localization not found; using bundled snapshot.')
        tooltip_raw = TOOLTIPS.read_bytes()
    data_path = LOCAL_DATA if LOCAL_DATA.exists() else DATA
    old_rows = json.loads(data_path.read_bytes())
    rows = old_rows if fresh_rows is None else fresh_rows
    result, report = generate(baseline,rows,tooltip_raw)
    if fresh_rows is not None: validate_refresh(old_rows,rows,report)
    summary(report)
    if dry: print('Dry run: no files changed.'); return
    if fresh_rows is not None: atomic(LOCAL_DATA,json_bytes(rows))
    if backup.exists() and backup.read_bytes() != baseline:
        old = backup.read_bytes(); archive = backup.with_name(backup.stem+'_'+digest(old)[:12]+backup.suffix)
        atomic(archive,old)
    atomic(backup,baseline)
    atomic(target,result)
    cfg['last_applied_sha256'] = digest(result); atomic(CONFIG,json_bytes(cfg))
    print('Installed:',target,'\nBackup:',backup)

def restore():
    cfg=config(); target=Path(cfg['localization_path']); backup=backup_for(target)
    baseline=backup.read_bytes(); decode_localization(baseline)
    if target.exists() and target.read_bytes()!=baseline and digest(target.read_bytes())!=cfg.get('last_applied_sha256') and target.read_bytes()!=OUT.read_bytes():
        raise ValueError('Current file was changed outside this tool; refusing to overwrite. Restore manually from backup if desired.')
    atomic(target,baseline); cfg['last_applied_sha256']=None; atomic(CONFIG,json_bytes(cfg)); print('Restored:',target)

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    s=sub.add_parser('setup'); s.add_argument('path',nargs='?')
    sub.add_parser('build'); sub.add_parser('refresh'); sub.add_parser('restore')
    s=sub.add_parser('install'); s.add_argument('--dry-run',action='store_true'); s.add_argument('--new-baseline',action='store_true')
    s=sub.add_parser('startup',help='Manage the opt-in login updater')
    group=s.add_mutually_exclusive_group(required=True)
    group.add_argument('--enable',action='store_true'); group.add_argument('--disable',action='store_true'); group.add_argument('--run',action='store_true')
    a=p.parse_args()
    try:
        if a.command=='setup': setup(a.path)
        elif a.command=='build': build()
        elif a.command=='refresh': build(True)
        elif a.command=='install': install(a.dry_run,a.new_baseline)
        elif a.command=='restore': restore()
        elif a.command=='startup':
            import startup
            if a.enable:
                target=Path(config()['localization_path'])
                if not target.is_file(): raise ValueError(f'Configured localization file not found: {target}')
                decode_localization(target.read_bytes())
                startup.enable()
            elif a.disable: startup.disable()
            elif not startup.run(): p.exit(1)
    except (OSError,ValueError,KeyError,TypeError) as e:
        p.exit(1,f'Error: {e}\n')

if __name__=='__main__': main()
