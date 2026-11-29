import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import startup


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
    def test_dirty_repository_and_running_game_stop_before_pull(self):
        dirty=subprocess.CompletedProcess([],0,stdout=' M user-file\n',stderr='')
        with patch.object(startup,'game_running',return_value=False), \
             patch.object(startup.subprocess,'run',return_value=dirty) as run:
            with self.assertRaisesRegex(RuntimeError,'local changes'): startup.update(io.StringIO())
            self.assertEqual(run.call_count,1)
        with patch.object(startup,'game_running',return_value=True), \
             patch.object(startup.subprocess,'run') as run:
            with self.assertRaisesRegex(RuntimeError,'running'): startup.update(io.StringIO())
            run.assert_not_called()
    def test_game_starting_during_pull_prevents_install(self):
        clean=subprocess.CompletedProcess([],0,stdout='',stderr='')
        with patch.object(startup,'game_running',side_effect=[False,True]), \
             patch.object(startup.subprocess,'run',return_value=clean) as run:
            with self.assertRaisesRegex(RuntimeError,'started during'): startup.update(io.StringIO())
            self.assertEqual(run.call_count,2)
    def test_failure_is_recorded(self):
        with tempfile.TemporaryDirectory() as d:
            log=Path(d)/'startup.log'
            with patch.object(startup,'LOG',log), \
                 patch.object(startup,'update',side_effect=RuntimeError('test failure')), \
                 patch.object(startup.shutil,'which',return_value=None):
                self.assertFalse(startup.run())
            self.assertIn('test failure',log.read_text(encoding='utf-8'))
    def test_fast_forward_runs_new_installer(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); origin=root/'origin.git'; work=root/'working'; other=root/'other'
            def git(*args, cwd=None):
                subprocess.run(['git',*args],cwd=cwd,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            def commit(cwd, message):
                git('-c','user.name=Test','-c','user.email=test@example.invalid',
                    'commit','-m',message,'-m','Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>',cwd=cwd)
            git('init','--bare','-b','main',str(origin))
            git('init','-b','main',str(work))
            (work/'searchmod.py').write_text('print("old installer")\n',encoding='utf-8')
            git('add','searchmod.py',cwd=work); commit(work,'initial')
            git('remote','add','origin',str(origin),cwd=work); git('push','-u','origin','main',cwd=work)
            git('clone',str(origin),str(other))
            (other/'searchmod.py').write_text('import sys\nprint("new installer", sys.argv[1])\n',encoding='utf-8')
            git('add','searchmod.py',cwd=other); commit(other,'update'); git('push',cwd=other)
            with (root/'log.txt').open('w+',encoding='utf-8') as log:
                with patch.object(startup,'ROOT',work), patch.object(startup,'game_running',return_value=False):
                    startup.update(log)
                log.seek(0)
                self.assertIn('new installer install',log.read())
            self.assertEqual(subprocess.check_output(['git','status','--porcelain'],cwd=work,text=True),'')


if __name__=='__main__': unittest.main()
