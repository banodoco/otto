"""Constrain detached Fleet test code to the checkout and private scratch."""
from pathlib import Path
import subprocess
import sys
import tempfile


def isolated(argv):
    """The full isolation command is part of the journal's Permit and proof hash."""
    if argv[0]!=sys.executable or sys.platform!='linux':
        raise ValueError('unsupported Fleet proof runtime')
    args=['/usr/bin/bwrap','--unshare-all','--die-with-parent','--new-session',
          '--cap-drop','ALL','--clearenv','--setenv','PATH','/usr/bin:/bin',
          '--setenv','HOME','/tmp','--setenv','LANG','C.UTF-8',
          '--setenv','GIT_CONFIG_NOSYSTEM','1','--setenv','GIT_ALLOW_PROTOCOL','file',
          '--proc','/proc','--dev','/dev','--tmpfs','/tmp']
    roots=['/usr','/bin','/lib','/lib64']
    for prefix in (sys.prefix,sys.base_prefix):
        path=Path(prefix).resolve(strict=True)
        if path.is_relative_to('/usr'):
            continue
        if not path.is_relative_to('/opt') or len(path.parts)<4 or str(path)!=prefix:
            raise ValueError('unapproved Python runtime root')
        if prefix not in roots:
            roots.append(prefix)
    for path in roots:
        args.extend(('--ro-bind',path,path))
    # Workspace.prove sets cwd to the detached clone, never to the host root.
    return (*args,'--ro-bind','.','/proof','--chdir','/proof','--',*argv)


def preflight():
    """Refuse before reservation when this installation cannot enforce proof isolation."""
    with tempfile.TemporaryDirectory() as directory:
        argv=isolated((sys.executable,'-I','-B','-c',
                       'import os, unittest; assert os.getcwd()=="/proof"'))
        subprocess.run(argv,cwd=directory,env={'PATH':'/usr/bin:/bin'},check=True,timeout=15,
                       stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
