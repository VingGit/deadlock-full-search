import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import searchmod as m

FIXTURE = json.loads((Path(__file__).parent/'tooltip_fixture.json').read_bytes())

def source(rows=FIXTURE):
    entries = ['"lang"','{','\t"Language" "English"','\t"Language_search" "English"','\t"Tokens"','\t{']
    for r in rows:
        entries += [f'\t\t"{r["class_name"]}" "{r["name"]}"',f'\t\t"{r["class_name"]}_search" "{r["name"]} TEST_ALIAS"']
    entries += ['\t\t"upgrade_missing_search" "Unknown"','\t\t// comment','\t}','}']
    return ('\r\n'.join(entries)+'\r\n').encode('utf-8-sig')

def tokens(raw):
    text,_=m.decode_localization(raw)
    return {x['key']:m.unescape(x['value']) for x in m.ENTRY.finditer(text)}

class GeneratorTests(unittest.TestCase):
    def test_examples(self):
        output,report=m.generate(source(),FIXTURE); t=tokens(output)
        for k,phrases in {
            'upgrade_mystic_reverb': ['6400','+8% Spirit Lifesteal','Passive 6.25s','50% Damage','+22% Imbued Lifesteal','-32% Move Speed','16m Radius','3s Delay Duration','short delay.'],
            'upgrade_surging_power': ['+15% Bullet Lifesteal','+10% Bullet Resist','+100 Bonus Health','+10% Weapon Damage','Active 30s','75% Bullet Lifesteal','34% Fire Rate','+75% Ammo','5s Duration','Upgrades From: Bullet Lifesteal'],
            'upgrade_vampire': ['Upgrades To: Vampiric Burst'],
            'upgrade_targeted_silence': ['Silenced','Silence does not interrupt channeling abilities.'],
        }.items():
            for phrase in phrases: self.assertIn(phrase,t[k+'_search'],(k,phrase))
        self.assertIn('TEST_ALIAS',t['upgrade_mystic_reverb_search']); self.assertEqual(report['unmatched'],['upgrade_missing'])
        self.assertNotIn('<span',t['upgrade_mystic_reverb_search'])
    def test_preservation(self):
        raw=source(); output,_=m.generate(raw,FIXTURE)
        self.assertTrue(output.startswith(b'\xef\xbb\xbf')); self.assertEqual(raw.count(b'\r\n'),output.count(b'\r\n'))
        before=tokens(raw); after=tokens(output); self.assertEqual(before.keys(),after.keys())
        for k in before:
            if not k.startswith('upgrade_') or not k.endswith('_search') or k=='upgrade_missing_search': self.assertEqual(before[k],after[k])
        self.assertEqual(m.generate(raw,FIXTURE)[0],output)
        self.assertEqual(m.generate(raw.decode('utf-8-sig').encode('utf-16'),FIXTURE)[0].decode('utf-16'),output.decode('utf-8-sig'))
    def test_formatting(self):
        for raw,prefix,suffix,expected in [(6.25,'','s','6.25s'),('16m','','m','16m'),('32','-','%','-32%'),('-3','{s:sign}','%','-3%'),('22','{s:sign}','%','+22%'),('2m','{s:sign}',' m','+2 m'),('0','','%','')]:
            self.assertEqual(m.property_text({'value':raw,'prefix':prefix,'postfix':suffix}),expected)
        self.assertEqual(m.clean('a<br>b &amp; <span>c</span>'),'a b & c')
    def test_invalid_input(self):
        for rows in [[],{},FIXTURE+FIXTURE]:
            with self.assertRaises(ValueError): m.generate(source(),rows)
        with self.assertRaises(ValueError): m.generate(b'not a localization',FIXTURE)
    def test_description_fallback_and_localized_label(self):
        tooltips = ('"lang"\n{\n"Language" "english"\n"Tokens"\n{\n'
                    '"upgrade_missing_desc" "Low health <span>damage</span> {s:Amount}"\n'
                    '"healamount_label" "Heal Amount"\n}\n}\n').encode()
        rows=json.loads(json.dumps(FIXTURE))
        record=rows[0]
        record['properties']['HealAmount']={'value':'210','tooltip_section':'passive'}
        output,report=m.generate(source(),rows,tooltips); t=tokens(output)
        self.assertIn('Unknown Low health damage',t['upgrade_missing_search'])
        self.assertNotIn('{s:Amount}',t['upgrade_missing_search'])
        self.assertIn('upgrade_missing',report['unmatched'])
        self.assertIn('upgrade_missing',report['fallback'])
        self.assertIn('Unresolved template: {s:Amount}',report['issues']['upgrade_missing'])
        self.assertIn('210 Heal Amount',t[record['class_name']+'_search'])
    def test_respawn_delay_label(self):
        record=json.loads(json.dumps(FIXTURE[0]))
        record['class_name']='upgrade_personal_rejuvenator'
        record['properties']['RespawnDelay']={'value':'5','postfix':'s','tooltip_section':'passive'}
        output,_=m.generate(source([record]),[record])
        self.assertIn('5s Respawn Delay',tokens(output)['upgrade_personal_rejuvenator_search'])
    def test_unreleased_entries_are_expanded(self):
        for key in ('upgrade_stackingdamageproc','upgrade_building_buster'):
            record=json.loads(json.dumps(FIXTURE[0])); record['class_name']=key
            raw=source(FIXTURE+[record]); original=tokens(raw)[key+'_search']
            tooltips=('"lang"\n{\n"Language" "english"\n"Tokens"\n{\n'
                      f'"{key}_desc" "Unreleased tooltip"\n}}\n}}\n').encode()
            for state in (None, (False,False), (True,True)):
                rows=json.loads(json.dumps(FIXTURE))
                if state:
                    record['shopable'],record['disabled']=state
                    rows.append(record.copy())
                output,report=m.generate(raw,rows,tooltips)
                self.assertTrue(tokens(output)[key+'_search'].startswith(original+' '))
                if state:
                    self.assertIn(key,report['matched'])
                else:
                    self.assertIn(key,report['fallback'])
                self.assertIn('upgrade_missing',report['unmatched'])
    def test_existing_brawl_search_entries_are_expanded(self):
        record=json.loads(json.dumps(FIXTURE[0]))
        record['class_name']='upgrade_brawl_example'
        record['shopable']=True; record['disabled']=False
        record['shop_image']='https://example.test/items/brawl/example.png'
        rows=FIXTURE+[record]; raw=source(rows); key=record['class_name']
        output,report=m.generate(raw,rows)
        self.assertTrue(tokens(output)[key+'_search'].startswith(tokens(raw)[key+'_search']+' '))
        self.assertIn(key,report['matched'])
        raw=raw.replace((f'\t\t"{key}_search" "{record["name"]} TEST_ALIAS"\r\n').encode(),b'')
        output,report=m.generate(raw,rows)
        self.assertNotIn(key+'_search',tokens(output))
        self.assertIn(key,report['missing_search_keys'])
    def test_repository_snapshot(self):
        raw=m.BASE.read_bytes(); rows=json.loads(m.DATA.read_bytes()); result,report=m.generate(raw,rows,m.TOOLTIPS.read_bytes())
        self.assertEqual(result,m.OUT.read_bytes()); self.assertEqual(report,json.loads(m.REPORT.read_bytes()))
        self.assertGreater(len(report['matched']),100)
        a,b=tokens(raw),tokens(result)
        self.assertEqual(a.keys(),b.keys())
        for k,v in a.items():
            if k not in {x+'_search' for x in report['matched']+report['fallback']}: self.assertEqual(v,b[k])
            else: self.assertTrue(b[k].startswith(v))

class InstallTests(unittest.TestCase):
    def test_install_restore_and_update(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); target=root/m.NAME; target.write_bytes(source()); cfg=root/'config.json'; backup=m.backup_for(target)
            with patch.multiple(m,CONFIG=cfg,LOCAL_DATA=root/'items.local.json'):
                m.setup(str(target)); m.install(dry=True); self.assertFalse(backup.exists())
                m.install(); first=target.read_bytes(); self.assertEqual(backup.read_bytes(),source())
                m.setup(str(target)); m.install(); self.assertEqual(target.read_bytes(),first)
                m.restore(); self.assertEqual(target.read_bytes(),source()); m.install()
                new=source().replace(b'TEST_ALIAS',b'NEW_ALIAS'); target.write_bytes(new)
                with self.assertRaises(ValueError): m.install()
                self.assertEqual(target.read_bytes(),new)
                m.install(new_baseline=True); self.assertEqual(backup.read_bytes(),new)
                self.assertEqual(len(list(root.glob('*_backup_*.txt'))),1)
                m.restore(); self.assertEqual(target.read_bytes(),new)
    def test_refresh_mock(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); base=root/'base.txt'; data=root/'items.json'; tooltips=root/'tooltips.txt'; out=root/'out.txt'; report=root/'report.json'
            base.write_bytes(m.BASE.read_bytes()); data.write_bytes(m.DATA.read_bytes()); tooltips.write_bytes(m.TOOLTIPS.read_bytes()); old=data.read_bytes()
            with patch.multiple(m,BASE=base,DATA=data,TOOLTIPS=tooltips,OUT=out,REPORT=report):
                with patch.object(m,'download',side_effect=[base.read_bytes(),old,tooltips.read_bytes()]): m.build(True)
                self.assertEqual(data.read_bytes(),old); self.assertTrue(out.exists())
                previous=out.read_bytes()
                with patch.object(m,'download',side_effect=[base.read_bytes(),b'[]',tooltips.read_bytes()]):
                    with self.assertRaises(ValueError): m.build(True)
                self.assertEqual(out.read_bytes(),previous); self.assertEqual(data.read_bytes(),old)

if __name__=='__main__': unittest.main()
