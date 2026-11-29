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
    def test_repository_snapshot(self):
        raw=m.BASE.read_bytes(); rows=json.loads(m.DATA.read_bytes()); result,report=m.generate(raw,rows)
        self.assertEqual(result,m.OUT.read_bytes()); self.assertEqual(report,json.loads(m.REPORT.read_bytes()))
        self.assertGreater(len(report['matched']),100)
        a,b=tokens(raw),tokens(result)
        self.assertEqual(a.keys(),b.keys())
        for k,v in a.items():
            if k not in {x+'_search' for x in report['matched']}: self.assertEqual(v,b[k])
            else: self.assertTrue(b[k].startswith(v))

class InstallTests(unittest.TestCase):
    def test_install_restore_and_update(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); target=root/m.NAME; target.write_bytes(source()); cfg=root/'config.json'; backup=m.backup_for(target)
            with patch.object(m,'CONFIG',cfg):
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
            root=Path(d); base=root/'base.txt'; data=root/'items.json'; out=root/'out.txt'; report=root/'report.json'
            base.write_bytes(m.BASE.read_bytes()); data.write_bytes(m.DATA.read_bytes()); old=data.read_bytes()
            with patch.multiple(m,BASE=base,DATA=data,OUT=out,REPORT=report):
                with patch.object(m,'download',side_effect=[base.read_bytes(),old]): m.build(True)
                self.assertEqual(data.read_bytes(),old); self.assertTrue(out.exists())
                previous=out.read_bytes()
                with patch.object(m,'download',side_effect=[base.read_bytes(),b'[]']):
                    with self.assertRaises(ValueError): m.build(True)
                self.assertEqual(out.read_bytes(),previous); self.assertEqual(data.read_bytes(),old)

if __name__=='__main__': unittest.main()
