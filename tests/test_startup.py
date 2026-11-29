import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import searchmod
import startup
from test_searchmod import FIXTURE, source, tokens


class StartupEntryTests(unittest.TestCase):
    def test_enable_disable_and_preserve_unowned_entry(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'autostart'/'updater'
            with patch.object(startup,'startup_path',return_value=path):
                startup.enable()
                content=path.read_bytes()
                self.assertIn(b'Deadlock Full Search',content)
                self.assertIn(b'startup',content)
                self.assertIn(b'--run',content)
                startup.enable()
                self.assertEqual(path.read_bytes(),content)
                path.write_bytes(b'unrelated user startup entry')
                with self.assertRaises(ValueError): startup.enable()
                with self.assertRaises(ValueError): startup.disable()
                self.assertEqual(path.read_bytes(),b'unrelated user startup entry')
                path.write_bytes(content)
                startup.disable()
                self.assertFalse(path.exists())
    def test_linux_desktop_escaping(self):
        self.assertEqual(startup.desktop_arg('a b%$`"\\c'),'"a b%%\\\\$\\\\`\\\\"\\\\\\\\c"')
        with self.assertRaises(ValueError): startup.desktop_arg('a\nb')


class StartupUpdateTests(unittest.TestCase):
    def test_running_game_stops_before_download(self):
        with patch.object(startup,'game_running',return_value=True), \
             patch.object(searchmod,'download') as download:
            with self.assertRaisesRegex(RuntimeError,'running'): startup.update(io.StringIO())
            download.assert_not_called()
    def test_game_starting_during_download_prevents_install(self):
        with patch.object(startup,'game_running',side_effect=[False,True]), \
             patch.object(searchmod,'download',return_value=b'[]'), \
             patch.object(searchmod,'install') as install:
            with self.assertRaisesRegex(RuntimeError,'started during'): startup.update(io.StringIO())
            install.assert_not_called()
    def test_failure_is_recorded(self):
        with tempfile.TemporaryDirectory() as d:
            log=Path(d)/'startup.log'
            with patch.object(startup,'LOG',log), \
                 patch.object(startup,'update',side_effect=RuntimeError('test failure')), \
                 patch.object(startup.shutil,'which',return_value=None):
                self.assertFalse(startup.run())
            self.assertIn('test failure',log.read_text(encoding='utf-8'))
    def test_downloads_data_and_installs_without_git(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); target=root/searchmod.NAME; target.write_bytes(source())
            config=root/'config.json'; data=root/'items.json'; cache=root/'items.local.json'
            old=json.loads(json.dumps(FIXTURE)); new=json.loads(json.dumps(FIXTURE))
            new[0]['cost']=12345; data.write_text(json.dumps(old),encoding='utf-8')
            with patch.object(searchmod,'CONFIG',config):
                searchmod.setup(str(target))
                with patch.multiple(searchmod,DATA=data,LOCAL_DATA=cache), \
                     patch.object(startup,'game_running',return_value=False), \
                     patch.object(searchmod,'download',return_value=json.dumps(new).encode()) as download, \
                     patch.object(startup.subprocess,'run',side_effect=AssertionError('unexpected subprocess')):
                    log=io.StringIO(); startup.update(log)
                    download.assert_called_once_with(searchmod.API)
                    self.assertIn('12345',tokens(target.read_bytes())[new[0]['class_name']+'_search'])
                    self.assertEqual(json.loads(cache.read_bytes()),new)
                    self.assertEqual(json.loads(data.read_bytes()),old)
                    self.assertEqual(searchmod.backup_for(target).read_bytes(),source())
                    self.assertIn('Update complete.',log.getvalue())
                    searchmod.install()
                    self.assertIn('12345',tokens(target.read_bytes())[new[0]['class_name']+'_search'])
    def test_invalid_download_leaves_files_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); target=root/searchmod.NAME; target.write_bytes(source())
            config=root/'config.json'; data=root/'items.json'; cache=root/'items.local.json'
            data.write_text(json.dumps(FIXTURE),encoding='utf-8')
            with patch.object(searchmod,'CONFIG',config):
                searchmod.setup(str(target))
                with patch.multiple(searchmod,DATA=data,LOCAL_DATA=cache), \
                     patch.object(startup,'game_running',return_value=False), \
                     patch.object(searchmod,'download',return_value=b'[]'):
                    with self.assertRaises(ValueError): startup.update(io.StringIO())
                    self.assertEqual(target.read_bytes(),source())
                    self.assertFalse(cache.exists())
                    self.assertFalse(searchmod.backup_for(target).exists())


if __name__=='__main__': unittest.main()
