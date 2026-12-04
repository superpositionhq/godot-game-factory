"""tools/validate-game.py on throwaway Godot game repos: a valid one (with five long-thread tasks on its orphan tasks
branch and a full Dataset.zip) and one broken variant per rule. Fixtures are made with plain git, no Godot and no PowerShell.

    python -m unittest discover -s tools/tests -p "test_validate_game.py" -v
"""
import hashlib, importlib.util, io, json, os, re, shutil, stat, subprocess, sys, tempfile, unittest, unittest.mock, warnings
import zipfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(TOOLS)
TEMPLATE = os.path.join(REPO, 'templates', 'godot-game')
MOBILE_TEMPLATE = os.path.join(REPO, 'templates', 'godot-game-mobile')


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(TOOLS, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vg = load('validate_game', 'validate-game.py')
SLUG = 'kiln-run'
HAS_LFS = subprocess.run(['git', 'lfs', 'version'], capture_output=True).returncode == 0
ENV = dict(os.environ, GIT_AUTHOR_NAME='dev_1', GIT_AUTHOR_EMAIL='dev_1@example.com', GIT_COMMITTER_NAME='dev_1',
           GIT_COMMITTER_EMAIL='dev_1@example.com', GIT_CONFIG_NOSYSTEM='1')
SIDECARS = vg.SPEC['repo']['sidecars']


def git(repo, *args, input=None):
    r = subprocess.run(['git', '-C', repo, *args], capture_output=True, env=ENV, input=input)
    if r.returncode != 0:
        raise RuntimeError(f'git {" ".join(args)}: {r.stderr.decode(errors="replace")}')
    return r.stdout.decode('utf-8', 'replace').strip()


def read(path, mode='r'):
    with open(path, mode, **({} if 'b' in mode else {'encoding': 'utf-8'})) as f:
        return f.read()


def write(repo, rel, data):
    p = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f:
        f.write(data if isinstance(data, bytes) else data.encode('utf-8'))


def rewrite(m, ds, rel, data):
    """A dataset file written again (or added), with its files[] entry and the totals to match."""
    write(ds, rel, data)
    if 'files' not in m:   # files[] is listed after the change
        return
    raw = read(os.path.join(ds, rel), 'rb')
    m['files'] = [f for f in m['files'] if f['path'] != rel] + [
        {'path': rel, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}]
    m['totals'] = {'files': len(m['files']), 'bytes': sum(f['bytes'] for f in m['files'])}


def uid(rel):
    return 'uid://' + hashlib.md5(rel.encode()).hexdigest()[:13]


def asset(repo, rel, data):
    """rel, and the sidecar the engine keeps beside it: an imported file's .import, a script's .uid."""
    write(repo, rel, data)
    ext = rel.rsplit('.', 1)[-1].lower()
    if ext in SIDECARS['imported_extensions']:
        write(repo, rel + '.import', f'[remap]\n\nimporter="texture"\nuid="{uid(rel)}"\n')
    elif ext in SIDECARS['uid_extensions']:
        write(repo, rel + '.uid', uid(rel) + '\n')


def code(cls, n):
    """A GDScript file of about n lines."""
    lines = [f'class_name {cls}', 'extends Node', '']
    lines += [f'var field{i}: float = {i}.0' for i in range(n - 3)]
    return '\n'.join(lines) + '\n'


SCENE = '[gd_scene format=3]\n\n[node name="{}" type="Node3D"]\n'


def commit(repo, msg):
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', msg)
    return git(repo, 'rev-parse', 'HEAD')


def set_tasks(repo, tasks, extra=None):
    """The orphan tasks branch with Tasks/<name>.json per task (plumbing: the work tree stays on main)."""
    entries = []
    for name, t in tasks.items():
        data = t if isinstance(t, str) else json.dumps(t, indent=2)   # a string as written: a file that is no JSON
        blob = git(repo, 'hash-object', '-w', '--stdin', input=data.encode())
        entries.append(f'100644 blob {blob}\t{name}.json')
    sub = git(repo, 'mktree', input=''.join(e + '\n' for e in entries).encode())
    root_entries = [f'040000 tree {sub}\tTasks']
    # These untagged fixtures were written before the strength cutoff, even when tested later.
    rows = ''.join(workflow_row(i, op='task.write', target=f'Tasks/{name}.json') + '\n'
                   for i, name in enumerate(tasks, 1))
    workflow = git(repo, 'hash-object', '-w', '--stdin', input=rows.encode())
    root_entries.append(f'100644 blob {workflow}\ttasks-workflow.jsonl')
    readme = git(repo, 'hash-object', '-w', '--stdin', input=b'# Tasks\n')
    root_entries.append(f'100644 blob {readme}\tREADME.md')
    root = git(repo, 'mktree', input=('\n'.join(root_entries) + '\n').encode())
    c = git(repo, 'commit-tree', root, *(extra or []), '-m', 'Tasks')
    git(repo, 'update-ref', 'refs/heads/tasks', c)
    return c


def workflow_row(n, op='project.create', **extra):
    row = {'schema': 'godot-workflow/v0', 'id': f'kr-{n:05d}', 'seq': n, 'time': f'2026-11-0{1 + n % 8}T10:00:00.000+01:00',
           'actor': 'agent', 'op': op, 'target': 'project.godot',
           'params': {'engine': 'godot 4.7.2'}, 'reason': 'Create the project', 'reason_source': 'agent_note',
           'source': {'script': 'new-game.ps1', 'sha256': 'a' * 64, 'commit': None}, 'status': 'observed'}
    row.update(extra)
    return json.dumps(row)


def template(rel, folder=TEMPLATE):
    """A template file as new-game.ps1 fills it in for this game."""
    text = read(os.path.join(folder, rel))
    for mark, value in (('__PROJECT__', 'KilnRun'), ('__TITLE__', 'Kiln Run'), ('__SLUG__', SLUG),
                        ('__GODOT_FEATURE__', vg.ENGINE), ('__ANDROID_NAME__', 'kilnrun')):
        text = text.replace(mark, value)
    return text


def make_game(repo):
    """A Godot 4.7 game with a long thread (4 commits, 6 game files, 124 code lines, 3 systems). Returns
    (start, reference) of that thread."""
    os.makedirs(repo)
    git(repo, 'init', '-q', '-b', 'main')
    hooks = os.path.join(os.path.dirname(repo), 'nohooks')
    os.makedirs(hooks, exist_ok=True)
    for k, v in (('core.hooksPath', hooks), ('core.autocrlf', 'false'), ('commit.gpgsign', 'false'),
                 ('user.name', 'dev_1'), ('user.email', 'dev_1@example.com')):
        git(repo, 'config', k, v)
    git(repo, 'lfs', 'install', '--local', '--skip-repo')   # its filters, none of its hooks (0.4 s a commit)
    for name in ('.gitignore', '.gitattributes'):
        shutil.copy(os.path.join(TEMPLATE, name), os.path.join(repo, name))
    for rel in ('project.godot', 'export_presets.cfg', 'Scripts/godot.ps1', 'Docs/ThirdPartyNotices.md',
                'steps/README.md'):
        write(repo, rel, template(rel))
    # the game's one third-party asset (assets.manifest.json's Crates), credited
    write(repo, 'Docs/ThirdPartyNotices.md', template('Docs/ThirdPartyNotices.md')
          + '\n## Crates\n\nCrates by Kenney (https://kenney.nl/assets), CC0 1.0.\n')
    for folder in ('Docs', 'Scripts', 'Dataset'):
        write(repo, f'{folder}/.gdignore', '')
    asset(repo, 'scenes/Main.tscn', SCENE.format('Main'))
    asset(repo, 'game/kiln.gd', code('Kiln', 30))
    asset(repo, 'assets/third_party/kenney/crate.png', b'\x89PNG\r\n\x1a\n' + b'\0' * 64)
    write(repo, 'assets/.drafts/ignored.gd', 'extends Node\n')            # the engine skips .name folders: no .uid
    write(repo, 'Docs/screenshots/hero.jpg', b'\xff\xd8\xff' + b'\1' * 64)   # under a .gdignore: no .import
    write(repo, 'README.md', '# Kiln Run\n\n![Kiln Run](Docs/screenshots/hero.jpg)\n\nA game.\n')
    write(repo, 'assets.manifest.json', json.dumps({'schema': 'assets-manifest/v1', 'project': 'KilnRun', 'assets': [
        {'name': 'Crates', 'source': 'Kenney', 'url': 'https://kenney.nl/assets', 'licence': 'CC0 1.0',
         'files': ['assets/third_party/kenney/']}]}, indent=2))
    write(repo, 'workflow.jsonl', workflow_row(1) + '\n' + workflow_row(
        2, op='user.direction', actor='user', target='design', params={'direction': 'Keep the hero on the ground.',
                                                                    'via': 'direct'},
        reason_source='user_direction') + '\n')
    start = commit(repo, 'Create the project')
    asset(repo, 'game/hero.gd', code('Hero', 40))
    start_c1 = commit(repo, 'Add the hero controller')
    asset(repo, 'game/hud.gd', code('Hud', 40))
    commit(repo, 'Add the score HUD')
    asset(repo, 'game/enemy.gd', code('Enemy', 40))
    asset(repo, 'scenes/Hero.tscn', SCENE.format('Hero'))
    commit(repo, 'Add enemies and the hero scene')
    with open(os.path.join(repo, 'project.godot'), 'a', encoding='utf-8', newline='\n') as f:
        f.write('\n[global_group]\n\nHazard=""\n')
    asset(repo, 'game/kiln.gd', code('Kiln', 34))
    ref = commit(repo, 'Group the hazards and fix the kiln')
    assert start_c1
    return start, ref


def task(start, ref, **over):
    t = {
        'name': f'{SLUG}-fix-hero-hud', 'title': 'Hero falls and the score freezes',
        'instruction': 'In scenario 2 the hero drops through the floor near the kiln and the score stops counting.',
        'engine': 'godot-4.7',
        'seed': {'game': SLUG, 'commit': start, 'reference': ref, 'kind': 'bug_fix'},
        'play_scene': 'res://scenes/Main.tscn', 'play_args': ['-scenario', '2'], 'player': {'tag': 'Player'},
        'difficulty': 'hard', 'tags': ['long-thread'],
        'limits': {'max_turns': 400, 'max_minutes': 480, 'max_usd': 150, 'tool_timeout_seconds': 1800},
        'milestones': [
            {'name': 'builds', 'checks': [{'name': 'player_builds', 'kind': 'build', 'weight': 0}]},
            {'name': 'boots', 'checks': [{'name': 'boots_clean', 'kind': 'boot', 'seconds': 60, 'weight': 0,
                                          'needs': ['player_builds']}]},
            {'name': 'fixed', 'checks': [
                {'name': 'hero_on_ground', 'kind': 'probe', 'weight': 3, 'needs': ['boots_clean'],
                 'describe': 'The hero stays on the ground near the kiln.', 'play': 'look',
                 'measure': {'probe': 'player', 'field': 'y', 'window': [3, 18], 'agg': 'min'},
                 'expect': {'op': '>=', 'calibrate': 0.5}},
                {'name': 'score_counts', 'kind': 'probe', 'needs': ['boots_clean'],
                 'describe': 'The score readout rises while the hero collects.',
                 'play': {'name': 'collect', 'seconds': 20, 'scene': 'res://scenes/Main.tscn',
                          'args': ['-scenario', '3'],
                          'inputs': [{'t': 1, 'key': '<Keyboard>/w', 'press': True},
                                     {'t': 6, 'key': '<Keyboard>/w', 'press': False},
                                     {'t': 7, 'key': '<Mouse>/delta/x', 'axis': 4.0},
                                     {'t': 8, 'widget': 'RetryButton', 'click': True}]},
                 'measure': {'probe': 'ui', 'field': 'number', 'agg': 'rises',
                             'select': {'kind': 'text', 'rect': [0, 0, 0.3, 0.1]}},
                 'expect': {'op': '>=', 'value': 1}},
                {'name': 'enemies_move', 'kind': 'probe', 'needs': ['boots_clean'],
                 'describe': 'The enemies move again.', 'play': 'drive',           # selected by what they do:
                 'measure': {'probe': 'objects', 'select': {'has': {'visible': True}},  # Enemy is only the reference's
                             'field': 'speed', 'of': 'max'},
                 'expect': {'op': '>', 'calibrate': 0.5}}]},
            {'name': 'still_works', 'checks': [
                {'name': 'hero_moves', 'kind': 'probe', 'weight': 0, 'needs': ['boots_clean'],
                 'describe': 'The hero still moves.', 'play': 'drive',
                 'measure': {'probe': 'player', 'field': 'moved', 'agg': 'max'}, 'expect': {'op': '>', 'value': 2}}]}]}
    pad_to_bar(t)
    t.update(over)
    return t


def pad_to_bar(t):
    """Fill a fixture task up to the task bar of 2026-11-26 (30 checks, 10 required probes in still_works): copies of
    its first outcome probe and of its first keep, under names of their own."""
    ms = {m['name']: m['checks'] for m in t['milestones']}
    keep, outcome = ms['still_works'][0], ms['fixed'][0]
    ms['still_works'] += [dict(keep, name=f'{keep["name"]}_{i}') for i in range(1, vg.MIN_REGRESSION_CHECKS)]
    have = sum(len(c) for c in ms.values())
    ms['fixed'] += [dict(outcome, name=f'{outcome["name"]}_{i}') for i in range(1, vg.MIN_TASK_CHECKS - have + 1)]


TASKS = ('fix-hero-hud', 'feat-enemy-glow', 'fix-kiln-tags', 'feat-score-hud', 'fix-hero-prefab')


def game_tasks(start, ref, **over):
    """The five hard tasks a valid game ships ({name: task}; they share the one thread); over changes the first."""
    tasks = {}
    for i, n in enumerate(TASKS):
        kind = 'feature' if n.startswith('feat-') else 'bug_fix'
        t = task(start, ref, name=f'{SLUG}-{n}', seed={'game': SLUG, 'commit': start, 'reference': ref, 'kind': kind},
                 **({'tags': ['long-thread', 'large-feature']} if n == 'feat-enemy-glow' else {}))
        tasks[t['name']] = dict(t, **over) if i == 0 else t
    return tasks


def errors(rep, area=None):
    return [m for s, a, m in rep.items if s == 'error' and (area is None or a.startswith(area))]


def onerror(fn, path, _):
    os.chmod(path, stat.S_IWRITE)
    fn(path)


BASE = {}   # the valid game, made once for the module (it takes seconds); every test works on a copy of it


def tearDownModule():
    if BASE:
        shutil.rmtree(BASE['tmp'], onerror=onerror)


@unittest.skipUnless(HAS_LFS, 'git-lfs is not installed')
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not BASE:
            tmp = tempfile.mkdtemp(prefix='ggfv')
            base = os.path.join(tmp, 'base', SLUG)
            start, ref = make_game(base)
            set_tasks(base, game_tasks(start, ref))
            BASE.update(tmp=tmp, base=base, start=start, ref=ref)
        cls.tmp = tempfile.mkdtemp(prefix='ggfv')
        cls.base, cls.start, cls.ref = BASE['base'], BASE['start'], BASE['ref']

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, onerror=onerror)

    def setUp(self):
        self.n = getattr(type(self), '_n', 0) + 1
        type(self)._n = self.n
        self.repo = os.path.join(self.tmp, f'{self._testMethodName[:20]}{self.n}', SLUG)
        shutil.copytree(self.base, self.repo, symlinks=True)

    def check(self):
        rep = vg.Report()
        vg.check_repo(rep, self.repo)
        return rep


class ValidGame(Base):
    def test_valid_repo(self):
        rep = self.check()
        self.assertEqual(errors(rep), [])
        notes = ' '.join(m for s, a, m in rep.items if s == 'note')
        self.assertIn('project.godot: Godot 4.7', notes)
        self.assertIn('5 task(s) on tasks', notes)

    def test_cli_exit_code(self):
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'validate-game.py'), self.repo, '--quiet'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('VALID'))

    def test_seed_on_start_branch(self):
        # a made start (godot-write-tasks section 2): S = the thread taken out, R = a child with main's tree
        s = git(self.repo, 'commit-tree', f'{self.start}^{{tree}}', '-p', self.ref, '-m', 'start')
        r = git(self.repo, 'commit-tree', f'{self.ref}^{{tree}}', '-p', s, '-m', 'reference')
        name = f'{SLUG}-fix-hero-hud'
        git(self.repo, 'update-ref', f'refs/heads/starts/{name}', r)
        set_tasks(self.repo, dict(game_tasks(self.start, self.ref), **{name: task(s, r)}))
        self.assertEqual(errors(self.check()), [])
        git(self.repo, 'update-ref', '-d', f'refs/heads/starts/{name}')
        self.assertTrue(any('is not a commit of this game' in e for e in errors(self.check())))


class Sidecars(Base):
    def test_missing_sidecar(self):
        os.remove(os.path.join(self.repo, 'game/kiln.gd.uid'))
        os.remove(os.path.join(self.repo, 'assets/third_party/kenney/crate.png.import'))
        commit(self.repo, 'Lose two sidecars')
        errs = errors(self.check(), 'repo: sidecars')
        self.assertTrue(any(e.startswith('game/kiln.gd: no .uid tracked') for e in errs), errs)
        self.assertTrue(any(e.startswith('assets/third_party/kenney/crate.png: no .import tracked') for e in errs), errs)
        self.assertEqual(len(errs), 2, errs)

    def test_orphan_sidecar(self):
        write(self.repo, 'assets/ghost.png.import', '[remap]\n')
        write(self.repo, 'game/gone.gd.uid', 'uid://b0gone\n')
        write(self.repo, 'game/bad.gd', 'extends Node\n')
        write(self.repo, 'game/bad.gd.uid', 'not a uid\n')
        commit(self.repo, 'Orphans')
        errs = errors(self.check(), 'repo: sidecars')
        self.assertTrue(any(e.startswith('assets/ghost.png.import: its file is not tracked') for e in errs), errs)
        self.assertTrue(any(e.startswith('game/gone.gd.uid: its file is not tracked') for e in errs), errs)
        self.assertTrue(any(e.startswith('game/bad.gd.uid: no uid') for e in errs), errs)
        self.assertEqual(len(errs), 3, errs)

    def test_sidecar_problems_unit(self):
        files = ['assets/a/b.png', 'assets/a/b.png.import', 'assets/c.wav', 'game/hero.gd', 'game/hero.gd.uid',
                 'game/hud.gd', 'game/glow.gdshader', 'assets/.hidden/x.png', '.github/workflows/ci.yml',
                 'Docs/.gdignore', 'Docs/screenshots/hero.jpg', 'Docs/old/shot.png.import', 'steps/build_yard.gd',
                 'assets/data/waves.txt', 'assets/sky.dds', 'assets/z.ogg.import', 'project.godot', 'icon.svg',
                 'icon.svg.import', 'assets/Données/Carte été.png', 'assets/Hero.GLB']
        missing, orphan, sidecars = vg.sidecar_problems(files, set(SIDECARS['imported_extensions']),
                                                        set(SIDECARS['uid_extensions']))
        self.assertEqual(missing, [('assets/Données/Carte été.png', '.import'), ('assets/Hero.GLB', '.import'),
                                   ('assets/c.wav', '.import'), ('assets/sky.dds', '.uid'),
                                   ('game/glow.gdshader', '.uid'), ('game/hud.gd', '.uid'),
                                   ('steps/build_yard.gd', '.uid')])
        self.assertEqual(orphan, ['assets/z.ogg.import'])
        self.assertEqual(sorted(sidecars), ['assets/a/b.png.import', 'assets/z.ogg.import', 'game/hero.gd.uid',
                                            'icon.svg.import'])

    def test_the_template_names_every_sidecar_type_as_text_and_every_imported_type_as_binary(self):
        """An .import and a .uid are plain git text in the template, and the format's lists follow the template's
        .gitattributes: the LFS extensions are its LFS patterns, the text extensions its text patterns."""
        attrs = read(os.path.join(TEMPLATE, '.gitattributes'))
        R = vg.SPEC['repo']
        for ext in ('import', 'uid', 'tscn', 'tres', 'gd', 'gdshader', 'godot', 'cfg'):
            self.assertIn(ext, R['text_extensions'])
            self.assertRegex(attrs, rf'(?m)^\*\.{ext} text eol=lf$')
        lfs = [re.sub(r'\[(.)(.)\]', lambda g: g.group(1).lower(), m)
               for m in re.findall(r'(?m)^\*\.(\S+) filter=lfs diff=lfs merge=lfs -text$', attrs)]
        self.assertEqual(sorted(lfs), sorted(R['lfs_required_extensions']))
        self.assertEqual(set(R['text_extensions']) & set(R['lfs_required_extensions']), set())


class RepoRules(Base):
    def test_banned_name(self):
        write(self.repo, 'assets/data/credits.txt', 'Made with Game-Factory tools.\n')
        write(self.repo, 'assets/data/paths.txt', 'Saved to C:/Users/Kilnmaker/AppData.\n')    # the machine's account
        asset(self.repo, 'steps/build_yard.gd', '# ran from C:/Users/Kilnmaker/Work\nextends SceneTree\n')  # a step that ran
        write(self.repo, 'Dataset/README.md', 'Built with Claude.\n')                       # the packager's, skipped
        commit(self.repo, 'Credits')
        with unittest.mock.patch.dict(os.environ, {'USERNAME': 'Kilnmaker'}):
            errs = errors(self.check(), 'repo: banned names')
        self.assertTrue(any(e.startswith('assets/data/credits.txt') for e in errs), errs)
        self.assertIn('assets/data/paths.txt: the account name x1', errs)
        self.assertEqual(len(errs), 2, errs)

    def test_factory_repo_name_banned(self):
        rx = vg.SPEC['repo']['banned_names']['patterns'][1]
        self.assertTrue(re.search(rx, 'cloned godot_game_factory here'))
        self.assertFalse(re.search(rx, f'the repo godot-game-{SLUG}'))   # a game's own repo name is no tool name

    def test_wrong_engine_and_main_scene(self):
        pg = os.path.join(self.repo, 'project.godot')
        text = read(pg)
        self.assertIn(f'PackedStringArray("{vg.ENGINE}"', text)
        write(self.repo, 'project.godot', text.replace(f'PackedStringArray("{vg.ENGINE}"', 'PackedStringArray("4.3"')
              .replace('res://scenes/Main.tscn', 'res://scenes/Gone.tscn'))
        commit(self.repo, 'Downgrade')
        errs = errors(self.check(), 'repo')
        self.assertIn("project.godot: config/features names Godot '4.3', not Godot 4.7", errs)
        self.assertIn('project.godot: run/main_scene res://scenes/Gone.tscn is not committed', errs)
        write(self.repo, 'project.godot', re.sub(r'(?m)^run/main_scene=.*\n|^config/features=.*\n', '', text))
        commit(self.repo, 'No scene, no engine')
        errs = errors(self.check(), 'repo')
        self.assertIn("project.godot: config/features names Godot '(none)', not Godot 4.7", errs)
        self.assertIn('project.godot: no run/main_scene (the scene the game starts in)', errs)
        os.remove(pg)
        commit(self.repo, 'No project')
        self.assertTrue(any(e.startswith(r'missing ^project\.godot$') for e in errors(self.check(), 'repo')))

    def test_the_format_names_the_machines_engine(self):
        """The engine version the format asks for is the one the machine installs (machine/godot.json `feature`)."""
        pinned = os.path.join(REPO, 'machine', 'godot.json')
        if not os.path.isfile(pinned):
            self.skipTest('no machine/godot.json')
        feature = json.loads(read(pinned))['feature']
        self.assertEqual(vg.SPEC['repo']['engine_versions'], [feature])
        self.assertEqual(vg.ENGINE, feature)
        self.assertEqual(vg.SCHEMAS['game-task']['properties']['engine']['const'], f'godot-{feature}')

    def test_gitignore_hides_assets(self):
        with open(os.path.join(self.repo, '.gitignore'), 'a') as f:
            f.write('Build/\nassets/third_party/\n*.import\n')
        commit(self.repo, 'Ignore too much')
        errs = errors(self.check(), 'repo: .gitignore')
        self.assertTrue(any(e.startswith('game/_probe_/Build/probe.gd would be git-ignored') for e in errs), errs)
        self.assertTrue(any(e.startswith('assets/third_party/_probe_/Probe.glb') for e in errs), errs)
        self.assertTrue(any(e.startswith('assets/_probe_/Probe.png.import') for e in errs), errs)

    def test_generated_folder_tracked_and_not_ignored(self):
        write(self.repo, '.gitignore', '/Dataset.zip\n/Dataset.pending.zip\n')
        write(self.repo, '.godot/global_script_class_cache.cfg', 'list=[]\n')
        write(self.repo, 'android/build/build.gradle', '// template\n')
        write(self.repo, 'release.keystore', 'secret\n')
        commit(self.repo, 'Oops')
        errs = errors(self.check(), 'repo')
        self.assertTrue(any('.godot/global_script_class_cache.cfg' in e for e in errs), errs)
        self.assertTrue(any(e.startswith('.godot/ is not ignored') for e in errs), errs)
        for what in ('(e.g. android/build/build.gradle): build output', '(e.g. release.keystore): a signing keystore',
                     'missing /.dataset/'):
            self.assertTrue(any(what in e for e in errs), (what, errs))

    def test_lfs(self):
        attrs = os.path.join(self.repo, '.gitattributes')
        text = read(attrs).replace('*.[pP][nN][gG] filter=lfs diff=lfs merge=lfs -text', '')
        write(self.repo, '.gitattributes', text + '*.tscn filter=lfs diff=lfs merge=lfs -text\n')
        asset(self.repo, 'assets/art/plain.png', b'\x89PNG\r\n\x1a\n' + b'\2' * 64)
        asset(self.repo, 'scenes/Crate.tscn', SCENE.format('Crate'))
        write(self.repo, 'assets/data/packed.tres', b'\0\1binary, under a text name')
        commit(self.repo, 'LFS mistakes')   # the copy's files are all re-added: the base's crate.png and scenes too
        self.assertIn('scenes/Main.tscn', git(self.repo, 'lfs', 'ls-files', '--name-only'))
        errs = errors(self.check(), 'repo: LFS')
        self.assertEqual(sorted(errs), sorted(
            [f'binary tracked in plain git: {f}' for f in ('assets/third_party/kenney/crate.png', 'assets/art/plain.png')] +
            [f"Godot text or GDScript in LFS: {f} (it loses its diffs and merges; .gitattributes must keep it plain git "
             "text, as the template's does)" for f in ('scenes/Crate.tscn', 'scenes/Hero.tscn', 'scenes/Main.tscn')]))
        self.assertIn(('warning', 'repo: LFS', 'binary content in plain git: assets/data/packed.tres (give its type an '
                       'LFS pattern in .gitattributes)'), self.check().items)
        real = subprocess.run

        def no_lfs(args, **kw):   # a machine without Git LFS: git says lfs is no git command
            if 'lfs' in args:
                return subprocess.CompletedProcess(args, 1, '', "git: 'lfs' is not a git command.")
            return real(args, **kw)
        with unittest.mock.patch.object(vg.subprocess, 'run', no_lfs):
            errs = errors(self.check(), 'repo: LFS')
        self.assertEqual(len(errs), 1, errs)
        self.assertTrue(errs[0].startswith('git lfs ls-files failed, so LFS is not checked'), errs)

    def test_assets_manifest(self):
        data = json.loads(read(os.path.join(self.repo, 'assets.manifest.json')))
        data['assets'].append({'name': 'Gone', 'source': 'x', 'url': 'https://x', 'licence': 'CC0',
                               'files': ['Content/Gone/', 'assets/Gone.glb']})
        crate = 'assets/third_party/kenney/crate.png'
        data['assets'] += [{'name': 'Ours', 'source': 'the studio', 'origin': 'studio', 'licence': 'own',
                            'files': [crate]},     # the schema's if: studio needs a description
                           {'name': 'Theirs', 'source': 'x', 'licence': 'CC0', 'files': [crate]}]   # else: an https url
        write(self.repo, 'assets.manifest.json', json.dumps(data))
        commit(self.repo, 'Manifest')
        errs = errors(self.check(), 'repo: assets.manifest.json')
        self.assertIn('asset path outside assets/ or addons/: Gone: Content/Gone/', errs)
        self.assertIn('listed asset file not present: Gone: assets/Gone.glb', errs)
        self.assertIn('$.assets[2] (Ours): origin studio needs a "description"', errs)
        self.assertTrue(any(e.startswith('$.assets[3] (Theirs): needs an https "url"') for e in errs), errs)

    def test_workflow_rows(self):
        with open(os.path.join(self.repo, 'workflow.jsonl'), 'a') as f:
            f.write(workflow_row(2) + '\n' + workflow_row(3, schema='other-workflow/v0') + '\n')
        commit(self.repo, 'Bad rows')
        errs = errors(self.check(), 'repo: workflow.jsonl')
        self.assertTrue(any('duplicate id kr-00002' in e for e in errs), errs)
        self.assertTrue(any('other-workflow/v0' in e for e in errs), errs)

    def test_readme(self):
        write(self.repo, 'README.md', '# Kiln Run\n\n![hero](Docs/screenshots/hero.jpg "The kiln")\n'
              '<img src="./Docs/screenshots/gone.jpg">\n![web](https://example.com/x.png)\n<!-- ![old](old.png) -->\n')
        commit(self.repo, 'Readme')
        rep = self.check()
        self.assertEqual(errors(rep, 'repo: README'), ['links Docs/screenshots/gone.jpg, which is not committed'])
        self.assertIn(('warning', 'repo: README', '2 images; the rule is a hero + gallery of 5-7 gameplay stills'),
                      rep.items)
        write(self.repo, 'README.md', '# Kiln Run\n\nNo stills yet.\n')
        commit(self.repo, 'Readme without stills')
        self.assertEqual(errors(self.check(), 'repo: README'), ['shows no gameplay image'])
        for f in ('workflow.jsonl', 'assets.manifest.json'):   # tracked, gone from the checkout: an error, no traceback
            os.remove(os.path.join(self.repo, f))
        self.assertEqual(errors(self.check(), 'repo')[0], '2 tracked file(s) not in the working tree (e.g. '
                                                          'assets.manifest.json): check out the release commit as it is')

    def test_task_files(self):
        set_tasks(self.repo, {f'{SLUG}-a': 'not json', f'{SLUG}-b': [1],
                              f'{SLUG}-c': task(self.start, self.ref, name='other')})
        errs = errors(self.check(), 'repo: Tasks')
        for what in (f'tasks:Tasks/{SLUG}-a.json: not JSON', f'tasks:Tasks/{SLUG}-b.json: not a task object',
                     f"tasks:Tasks/{SLUG}-c.json: name 'other' differs from the file name"):
            self.assertTrue(any(e.startswith(what) for e in errs), (what, errs))
        set_tasks(self.repo, {})
        self.assertTrue(any(e.startswith('no task files in Tasks/ on tasks') for e in errors(self.check(), 'repo: Tasks')))

    def test_tasks_on_main(self):
        write(self.repo, f'Tasks/{SLUG}-x.json', '{}')
        commit(self.repo, 'Tasks on main')
        errs = errors(self.check(), 'repo: Tasks')
        self.assertTrue(any(e.startswith('main tracks 1 path(s) under Tasks/') for e in errs), errs)

    def test_tasks_branch_not_orphan(self):
        set_tasks(self.repo, game_tasks(self.start, self.ref), extra=['-p', self.ref])
        self.assertTrue(any('shares history with main' in e for e in errors(self.check(), 'repo: Tasks')))

    def test_no_tasks_branch(self):
        git(self.repo, 'update-ref', '-d', 'refs/heads/tasks')
        self.assertTrue(any(e.startswith('no tasks branch') for e in errors(self.check(), 'repo: Tasks')))


class TaskRules(Base):
    def check(self):   # these tests change the tasks branch alone: its rules, without the rest of the repo's
        rep = vg.Report()
        vg.check_repo_tasks(rep, self.repo)
        return rep

    def tasks(self, **over):
        set_tasks(self.repo, game_tasks(self.start, self.ref, **over))
        return errors(self.check(), 'repo: Tasks')

    def probe(self, i, **measure):
        t = task(self.start, self.ref)
        t['milestones'][2]['checks'][i]['measure'] = measure
        return t['milestones']

    def test_easy(self):
        errs = self.tasks(difficulty='easy')
        self.assertTrue(any("difficulty 'easy'" in e for e in errs), errs)

    def test_fewer_than_five_tasks(self):
        tasks = game_tasks(self.start, self.ref)
        del tasks[f'{SLUG}-{TASKS[-1]}']
        set_tasks(self.repo, tasks)
        self.assertEqual(errors(self.check(), 'repo: Tasks'),
                         ['tasks: 4 task(s): a game ships at least 5 (godot-write-tasks section 1)'])

    def test_at_least_four_hard(self):
        self.assertEqual(self.tasks(difficulty='medium'), [])   # four hard and one medium: the game stands
        tasks = game_tasks(self.start, self.ref, difficulty='medium')
        del tasks[f'{SLUG}-{TASKS[1]}']['difficulty']           # no difficulty: medium, the schema's default
        set_tasks(self.repo, tasks)
        self.assertEqual(errors(self.check(), 'repo: Tasks'),
                         [f'tasks: 3 hard task(s): a game needs at least 4 hard tasks (medium: {SLUG}-{TASKS[1]}, '
                          f'{SLUG}-{TASKS[0]}); the others may be medium (godot-write-tasks section 1)'])
        tasks[f'{SLUG}-{TASKS[0]}']['difficulty'] = 'hard'
        set_tasks(self.repo, tasks)
        self.assertEqual(errors(self.check(), 'repo: Tasks'), [])   # four hard, and the one that names none is medium
        for i in range(6):                                      # ten tasks, four hard and six medium: the game stands
            t = dict(tasks[f'{SLUG}-{TASKS[0]}'], name=f'{SLUG}-fix-more-{i}', difficulty='medium')
            tasks[t['name']] = t
        set_tasks(self.repo, tasks)
        self.assertEqual(errors(self.check(), 'repo: Tasks'), [])

    def test_reference_only_name(self):
        ms = self.probe(2, probe='objects', select={'component': 'Enemy', 'has': {'visible': True}}, field='speed', of='max')
        self.assertEqual(self.tasks(milestones=ms),
                         [f'tasks:Tasks/{SLUG}-{TASKS[0]}.json: check enemies_move names Enemy, which only the reference '
                          'has: another fair build names it otherwise; select by what it does or where it is '
                          '(godot-write-tasks section 5)'])
        ms[2]['checks'][2]['measure']['select']['component'] = 'Kiln'   # the start has it: any build can match it
        self.assertEqual(self.tasks(milestones=ms), [])
        for name in ('enemy', 'Hazard'):   # a script by its file name, a group project.godot lists: the reference's
            ms[2]['checks'][2]['measure']['select'] = {'component' if name == 'enemy' else 'tag': name}
            self.assertEqual(len(self.tasks(milestones=ms)), 1, name)
        ms[2]['checks'][2]['required'] = False                          # an optional probe gates nothing
        errs = self.tasks(milestones=ms)
        self.assertFalse([e for e in errs if 'only the reference' in e], errs)
        ms = task(self.start, self.ref)['milestones']                   # a scene only the reference has
        ms[2]['checks'][1]['play']['scene'] = 'res://scenes/Hero.tscn'
        self.assertEqual(len([e for e in self.tasks(milestones=ms) if 'names res://scenes/Hero.tscn, which only' in e]), 1)
        ms = task(self.start, self.ref)['milestones']                   # a contact stage's select
        ms[2]['checks'][1]['play']['inputs'].append({'t': 3, 'pin': {'component': 'Enemy'}, 'hold': 1})
        self.assertEqual(len([e for e in self.tasks(milestones=ms) if 'names Enemy, which only the reference' in e]), 1)

    def test_reference_only_play_inputs(self):
        """A play's clicks and touches, its stages' property paths, the scenes it loads and the flags and scenarios it
        starts with name nothing only the reference has; a control the instruction states is the instruction's."""
        def play_errs(ms, **over):
            return [e for e in self.tasks(milestones=ms, **over) if 'only the reference has' in e]

        def with_input(*inputs, args=None):
            ms = task(self.start, self.ref)['milestones']
            play = ms[2]['checks'][1]['play']
            play['inputs'] = play['inputs'] + list(inputs)
            if args is not None:
                play['args'] = args
            return ms

        ms = with_input({'t': 9, 'widget': 'Enemy', 'click': True})
        self.assertEqual(play_errs(ms), [f"tasks:Tasks/{SLUG}-{TASKS[0]}.json: check score_counts clicks or touches "
                                         "'Enemy', which only the reference has and the instruction doesn't state: "
                                         "another fair build names it otherwise; press it by words the instruction "
                                         "quotes or a name the start has (godot-write-tasks section 4)"])
        told = task(self.start, self.ref)['instruction'] + ' Then QA presses the button reading ENEMY.'
        self.assertEqual(play_errs(ms, instruction=told), [])               # the instruction states it
        self.assertEqual(play_errs(with_input({'t': 9, 'widget': 'Kiln', 'click': True})), [])   # the start has it
        self.assertEqual(play_errs(with_input({'t': 9, 'widget': 'Ene*', 'click': True})), [])   # a wildcard
        errs = play_errs(with_input({'t': 9, 'set': 'field30', 'on': {'component': 'Kiln'}, 'value': 1}))
        self.assertEqual(len(errs), 1, errs)                                # a member only the reference has
        self.assertIn('check score_counts names field30', errs[0])
        self.assertEqual(play_errs(with_input({'t': 9, 'set': 'field5', 'on': {'component': 'Kiln'}, 'value': 1})), [])
        errs = play_errs(with_input({'t': 9, 'scene': 'res://scenes/Hero.tscn'}))   # a scene load
        self.assertEqual(len([e for e in errs if 'names res://scenes/Hero.tscn' in e]), 1, errs)
        errs = play_errs(with_input(args=['-scenario', '3', '-field30']))   # a flag only the reference reads
        self.assertEqual(errs, [f'tasks:Tasks/{SLUG}-{TASKS[0]}.json: check score_counts starts with -field30, which '
                                'only the reference has: a play starts from a scene, scenario or flag the start has '
                                '(godot-write-tasks section 4)'])
        self.assertEqual(play_errs(with_input(args=['-scenario', '3', '-field5'])), [])
        errs = play_errs(task(self.start, self.ref)['milestones'], play_args=['-scenario', '2', '--field30'])
        self.assertEqual(len([e for e in errs if 'the task starts with --field30' in e]), 1, errs)
        ms = task(self.start, self.ref)['milestones']                       # a measure's property path
        ms[2]['checks'][2]['measure'] = {'probe': 'objects', 'select': {'component': 'Kiln'}, 'field': 'prop:field30',
                                         'of': 'max'}
        self.assertEqual(len([e for e in play_errs(ms) if 'names field30' in e]), 1)
        ms = task(self.start, self.ref)['milestones']                       # a required judge's own plays
        judge = {'name': 'looks_as_asked', 'kind': 'judge', 'needs': ['boots_clean'], 'question': 'q',
                 'rubric': [{'key': 'k', 'criterion': 'c'}],
                 'plays': [{'name': 'open_enemy', 'seconds': 6, 'inputs': [{'t': 1, 'widget': 'Enemy', 'click': True}]}]}
        ms[2]['checks'].append(judge)
        self.assertEqual(len([e for e in play_errs(ms) if 'check looks_as_asked clicks or touches' in e]), 1)
        judge['required'] = False                                           # an optional judge gates nothing
        self.assertEqual(play_errs(ms), [])

    def test_reference_only_scenario(self):
        """A scenario number the start's scenario list doesn't hold and the reference's does is never played."""
        scenarios = 'extends Node\nconst SCENES: Array[String] = [{}]\n'
        write(self.repo, 'game/scenarios.gd', scenarios.format('"res://scenes/Main.tscn", "res://scenes/Main.tscn"'))
        start = commit(self.repo, 'Two scenarios')
        write(self.repo, 'game/scenarios.gd', scenarios.format(', '.join(['"res://scenes/Main.tscn"'] * 3)))
        ref = commit(self.repo, 'A third scenario')
        t = task(start, ref)
        t['milestones'][2]['checks'][1]['play']['args'] = ['-scenario', '3']
        self.assertIn(('score_counts', 'scenario 3', 'start'), vg.reference_only_names(self.repo, t))
        t['milestones'][2]['checks'][1]['play']['args'] = ['-scenario', '2']
        self.assertEqual(vg.reference_only_names(self.repo, t), [])

    def test_never_literal(self):
        ms = self.probe(2, probe='objects', select={'component': 'Kiln'}, field='spin', of='max')
        ms[2]['checks'][2]['expect'] = {'op': '>', 'value': 3}
        errs = self.tasks(milestones=ms)
        self.assertTrue(any("objects measure's spin depends on what a build chose" in e for e in errs), errs)
        for probe, field in (('audio', 'level'), ('components', 'intensity'), ('components', 'extent_y'),
                             ('objects', 'spread'), ('objects', 'bounds_change'), ('objects', 'pose_change')):
            m = {'probe': probe, 'field': field}
            if probe == 'components':
                m['select'] = {'component': 'Light3D'}
            if probe == 'objects':
                m.update(select={'tag': 'crate'}, of='max')
            c = {'name': 'x', 'kind': 'probe', 'describe': 'x', 'play': 'look', 'measure': m,
                 'expect': {'op': '>', 'value': 0.1}}
            self.assertEqual(list(vg.check_schema(c, vg.SCHEMAS['game-task']['$defs']['Probe'],
                                                  vg.SCHEMAS['game-task'])), [], field)
            self.assertTrue(any('never a literal' in e for e in vg.probe_errors(c, {}, 'r', {})), field)


    def test_pieces_triangles_and_ground_range_are_never_literal(self):
        """How many triangles a fair build's pieces hold and how much its ground rises and falls depend on what it chose;
        counts of pieces and heights take a literal. A mouse move spread over seconds is a task play's input."""
        schema = vg.SCHEMAS['game-task']
        for m, literal in (({'probe': 'pieces', 'select': {'component': 'MultiMeshInstance3D'}, 'field': 'triangles'}, False),
                           ({'probe': 'pieces', 'select': {}, 'field': 'visible_triangles'}, False),
                           ({'probe': 'ground', 'box': [0, 0, 10, 10], 'grid': 12, 'field': 'range'}, False),
                           ({'probe': 'pieces', 'select': {'mesh': 'Rock*', 'owner': {'tag': 'yard'}}, 'field': 'count'}, True),
                           ({'probe': 'ground', 'xz': [1, 2], 'select': {'name': 'Terrain'}, 'field': 'height'}, True)):
            c = {'name': 'x', 'kind': 'probe', 'describe': 'x', 'play': 'look', 'measure': m,
                 'expect': {'op': '>', 'value': 1}}
            self.assertEqual(list(vg.check_schema(c, schema['$defs']['Probe'], schema)), [], m)
            self.assertEqual(not any('never a literal' in e for e in vg.probe_errors(c, {}, 'r', {})), literal, m)
        play = {'name': 'look_about', 'seconds': 5, 'inputs': [{'t': 1, 'move': [300, -40], 'over': 2},
                                                               {'t': 3, 'move': [-10, 0], 'over': 2}]}   # ends at 5 s
        c = {'name': 'x', 'kind': 'probe', 'describe': 'x', 'play': play, 'measure': {'probe': 'player', 'field': 'y'},
             'expect': {'op': '>', 'value': 1}}
        self.assertEqual(list(vg.check_schema(c, schema['$defs']['Probe'], schema)), [])
        self.assertEqual(vg.probe_errors(c, {}, 'r', {}), [])

    def test_drawn_takes_a_place_and_only_drawn_is_literal(self):
        """A drawn measure: near a point or along a line, valid by the schema; every field but `drawn` depends on what a
        build drew, so it is calibrated or relative to the start."""
        schema = vg.SCHEMAS['game-task']
        for m in ({'probe': 'drawn', 'line': {'from': {'player': True}, 'to': {'camera': True, 'forward': 20},
                                              'radius': 0.5}, 'field': 'reach'},
                  {'probe': 'drawn', 'near': {'point': {'player': True}, 'radius': 1, 'y_min': 0, 'y_relative': True},
                   'field': 'motion'}):
            c = {'name': 'x', 'kind': 'probe', 'describe': 'x', 'play': 'look', 'measure': m,
                 'expect': {'op': '>', 'value': 0.1}}
            self.assertEqual(list(vg.check_schema(c, schema['$defs']['Probe'], schema)), [], m)
            self.assertTrue(any('never a literal' in e for e in vg.probe_errors(c, {}, 'r', {})), m)
        c = {'name': 'x', 'kind': 'probe', 'describe': 'x', 'play': 'look', 'expect': {'op': '>=', 'value': 1},
             'measure': {'probe': 'drawn', 'near': {'point': {'xyz': [0, 1, 0]}, 'radius': 2}, 'field': 'drawn'}}
        self.assertEqual(list(vg.check_schema(c, schema['$defs']['Probe'], schema)), [])
        self.assertEqual(vg.probe_errors(c, {}, 'r', {}), [], 'drawn takes a literal')

    def test_spread_and_the_moves_are_calibrated_only(self):
        """spread, bounds_change and pose_change read 0 at the start of most plays: a threshold relative to the start
        says nothing, so only a calibrated one is valid."""
        for field in ('spread', 'bounds_change', 'pose_change'):
            for expect, bad in (({'op': '>', 'calibrate': 0.5}, False), ({'op': '>', 'start_times': 2}, True),
                                ({'op': '>', 'start_plus': 0.5}, True)):
                c = {'name': 'x', 'kind': 'probe', 'describe': 'x', 'play': 'look', 'expect': expect,
                     'measure': {'probe': 'objects', 'select': {'tag': 'crate'}, 'field': field, 'of': 'max'}}
                errs = [e for e in vg.probe_errors(c, {}, 'r', {}) if 'calibrate it' in e]
                self.assertEqual(bool(errs), bad, (field, expect, errs))
        near = {'point': {'xyz': [0, 1, 0]}, 'radius': 2}
        for expect, bad in (({'op': '>', 'start_plus': 0.1}, True), ({'op': '>', 'calibrate': 0.5}, False)):
            c = {'name': 'x', 'kind': 'probe', 'describe': 'x', 'play': 'look', 'expect': expect,
                 'measure': {'probe': 'drawn', 'near': near, 'field': 'base_change'}}
            self.assertEqual(bool([e for e in vg.probe_errors(c, {}, 'r', {}) if 'calibrate it' in e]), bad,
                             ('base_change', expect))
        c = {'name': 'x', 'kind': 'probe', 'describe': 'x', 'play': 'look', 'expect': {'op': '>', 'start_plus': 5},
             'measure': {'probe': 'objects', 'select': {'tag': 'crate'}, 'field': 'spin', 'of': 'max'}}
        self.assertFalse([e for e in vg.probe_errors(c, {}, 'r', {}) if 'calibrate it' in e], 'spin may be relative')

    def test_changed_takes_a_literal(self):
        """objects `changed` is a fact (the object differs from its first sample): a literal threshold is valid."""
        c = {'name': 'x', 'kind': 'probe', 'describe': 'x', 'play': 'look',
             'measure': {'probe': 'objects', 'select': {'tag': 'crate'}, 'field': 'changed', 'of': 'all'},
             'expect': {'op': '==', 'value': 1}}
        self.assertEqual(list(vg.check_schema(c, vg.SCHEMAS['game-task']['$defs']['Probe'], vg.SCHEMAS['game-task'])), [])
        self.assertFalse([e for e in vg.probe_errors(c, {}, 'r', {}) if 'never a literal' in e])
    def test_every_never_literal_field_is_a_field_of_its_kind(self):
        """A field named in NEVER_LITERAL is one the schema has for that kind (a rule for a field that is gone would
        never be checked)."""
        S = vg.SCHEMAS['game-task']
        kinds = S['$defs']['Probe']['properties']['measure']['discriminator']['mapping']
        for probe, fields in vg.NEVER_LITERAL.items():
            schema = S['$defs'][kinds[probe].split('/')[-1]]['properties']['field']
            for f in fields:
                self.assertEqual(list(vg.check_schema(f, schema, S)), [], (probe, f))

    def test_refused_play_args(self):
        ms = task(self.start, self.ref)['milestones']
        ms[2]['checks'][1]['play']['args'] = ['--fullscreen', '100', '--taskProbe=x', '-Scenario', 'quit-field']
        errs = self.tasks(play_args=['--headless', '-scenario', '2'], milestones=ms)
        self.assertTrue(any("play_args can't set -headless" in e for e in errs), errs)
        self.assertTrue(any("a task play can't set -fullscreen" in e for e in errs), errs)
        self.assertTrue(any("a task play can't set -taskProbe" in e for e in errs), errs)
        self.assertFalse(any('Scenario' in e or 'quit-field' in e for e in errs), errs)

    def test_denied_play_args_unit(self):
        self.assertEqual(list(vg.denied_play_args(
            ['--headless', '--path', 'x', '--log-file', 'x', '--fixed-fps', '30', '--disable-vsync', '--audio-driver',
             'Dummy', '--quit', '--quit-after', '5', '--script', 'x.gd', '--import', '--editor', '--main-pack', 'x.pck',
             '--display-driver', 'headless', '--position', '0,0', '--screen', '1', '--Fullscreen', '-maximized',
             '--windowed', '--single-window', '-shots', '4', '-shotDir', 'x', '-taskProbeSeconds=9', '-ok', 'headless',
             '-autoplay', '-scenario', '2', '-size', '960x540', '--resolution', '1280x720', '--rendering-method',
             'forward_plus', '--Rendering-Driver', 'vulkan', '--write-movie', 'x.avi', 'size', 'rendering-method'])),
            ['headless', 'path', 'log-file', 'fixed-fps', 'disable-vsync', 'audio-driver', 'quit', 'quit-after',
             'script', 'import', 'editor', 'main-pack', 'display-driver', 'position', 'screen', 'Fullscreen',
             'maximized', 'windowed', 'single-window', 'shots', 'shotDir', 'taskProbeSeconds', 'size', 'resolution',
             'rendering-method', 'Rendering-Driver', 'write-movie'])

    def test_bad_schema_field(self):
        ms = self.probe(2, probe='objects', select={'class': 'Enemy'}, field='bb:Speed')
        errs = self.tasks(milestones=ms, play_map='/Game/Maps/L_X')
        self.assertTrue(any('unexpected key "play_map"' in e for e in errs), errs)
        self.assertTrue(any('measure.select: unexpected key "class"' in e for e in errs), errs)
        self.assertTrue(any("measure.field: 'bb:Speed' does not match" in e for e in errs), errs)

    def test_seed_not_the_factorys_engine(self):
        old_project = read(os.path.join(self.repo, 'project.godot')).replace(f'"{vg.ENGINE}"', '"4.3"')
        pv = git(self.repo, 'hash-object', '-w', '--stdin', input=old_project.encode())
        git(self.repo, 'read-tree', self.start)
        git(self.repo, 'update-index', '--add', '--cacheinfo', f'100644,{pv},project.godot')
        tree = git(self.repo, 'write-tree')
        git(self.repo, 'read-tree', 'HEAD')
        old = git(self.repo, 'commit-tree', tree, '-p', self.ref, '-m', 'old engine')
        r = git(self.repo, 'commit-tree', f'{self.ref}^{{tree}}', '-p', old, '-m', 'ref')
        name = f'{SLUG}-fix-hero-hud'
        git(self.repo, 'update-ref', f'refs/heads/starts/{name}', r)
        set_tasks(self.repo, dict(game_tasks(self.start, self.ref), **{name: task(old, r)}))
        errs = errors(self.check(), 'repo: Tasks')
        self.assertTrue(any(f'seed.commit {old[:12]} is a Godot 4.3 project' in e for e in errs), errs)
        self.assertFalse(any('seed.reference' in e and 'project' in e for e in errs), errs)

    def test_short_thread(self):
        """The size of a span is a soft bar: a start and a reference one commit apart get a warning for each number
        they are under, and no error."""
        set_tasks(self.repo, game_tasks(self.start, self.ref, seed={
            'game': SLUG, 'commit': git(self.repo, 'rev-parse', f'{self.ref}~1'), 'reference': self.ref,
            'kind': 'bug_fix'}))
        rep = self.check()
        self.assertEqual(errors(rep, 'repo: Tasks'), [])
        warned = [m for s, a, m in rep.items if s == 'warning' and a.startswith('repo: Tasks')]
        for floor in ('game file(s) against the start, fewer than 5', 'code line(s) against the start, fewer than 100',
                      'commit(s) change the game from seed.commit to seed.reference, fewer than 4'):
            self.assertTrue(any(floor in m and 'soft bar' in m for m in warned), (floor, warned))
        if not os.path.isfile(os.path.join(TOOLS, 'thread-stats.py')):
            self.skipTest('no thread-stats.py')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'thread-stats.py'), self.repo, self.ref, '--span',
                            f'{self.start}..{self.ref}'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)   # counted as the validator counts: the whole thread meets the floors
        self.assertIn('span: 4 game commit(s), 6 game file(s), 124 code line(s), 3 system(s) (code, config, scene)',
                      r.stdout)
        self.assertIn('below the floors on its own: 1 game commits (floor 4); 2 game files (floor 5)', r.stdout)

    def test_noop_and_outcomes(self):
        ms = task(self.start, self.ref)['milestones']
        ms[0]['checks'][0]['weight'] = 1
        del ms[2]['checks'][2]
        errs = self.tasks(milestones=ms, tags=[], seed={'game': 'other', 'commit': self.start, 'kind': 'feature'})
        for what in ('a no-op passes it', 'no long-thread tag', 'no seed.reference', 'fewer than 3',
                     "seed.game 'other' is not this game"):
            self.assertTrue(any(what in e for e in errs), (what, errs))

    def test_a_weight_0_guard_is_no_outcome(self):
        ms = task(self.start, self.ref)['milestones']
        self.assertEqual(self.tasks(milestones=ms), [])
        for c in ms[2]['checks'][2:]:      # guards: they gate and pay nothing (the padding's copies too)
            c['weight'] = 0
        self.assertEqual(self.tasks(milestones=ms),
                         [f'tasks:Tasks/{SLUG}-{TASKS[0]}.json: 2 required outcome probe(s) outside still_works, fewer '
                          'than 3 (a required probe of weight 0 is a guard, not an outcome) (godot-write-tasks section 1: '
                          'only long threads of multiple edits)'])
        guard = dict(ms[2]['checks'][2], name='hud_kept_guard')
        ms[2]['checks'][2]['weight'] = 1
        for c in ms[2]['checks'][3:]:
            c['weight'] = 1
        ms[2]['checks'].append(guard)      # a guard beside three outcomes
        self.assertEqual(self.tasks(milestones=ms), [])

    def test_probe_rules(self):
        t = task(self.start, self.ref)
        checks = t['milestones'][2]['checks']
        checks[0]['measure'] = {'probe': 'player', 'field': 'dist', 'agg': 'min'}
        checks[2]['measure'] = {'probe': 'components', 'select': {'near': {'point': {'player': True}, 'radius': 5,
                                                                          'y_min': 2, 'y_max': 1}}, 'field': 'count'}
        errs = vg.task_semantic_errors(t)
        for what in ('dist is the distance to its `to` point', 'names its component, or `effect`', 'y_min < y_max'):
            self.assertTrue(any(what in e for e in errs), (what, errs))

    def test_no_games_tasks_choose_a_renderer_or_a_size(self):
        ms = task(self.start, self.ref)['milestones']
        ms[2]['checks'][1]['play']['args'] = ['-scenario', '3', '--rendering-method', 'forward_plus']
        errs = self.tasks(play_args=['-size', '1280x720'], milestones=ms)
        self.assertTrue(any("play_args can't set -size" in e for e in errs), errs)
        self.assertTrue(any("a task play can't set -rendering-method" in e for e in errs), errs)


class TaskBar(unittest.TestCase):
    """The task bar of 2026-11-26: at least 30 checks a task, at least 10 regression checks (required probes in
    still_works), a large-feature task's seed a feature, and at least one large-feature task a game; errors for a game
    made from now on, warnings with --task-bar warn."""

    @staticmethod
    def task(checks=30, still=10, tags=('long-thread',), kind='feature'):
        probe = {'kind': 'probe', 'play': 'look', 'measure': {'probe': 'player', 'field': 'y', 'agg': 'min'},
                 'expect': {'op': '>=', 'value': 0}}
        keeps = [dict(probe, name=f'keep{i}', weight=0) for i in range(still)]
        outcomes = [dict(probe, name=f'out{i}') for i in range(checks - still)]
        return {'tags': list(tags), 'seed': {'kind': kind},
                'milestones': [{'name': 'done', 'checks': outcomes}, {'name': 'still_works', 'checks': keeps}]}

    def test_a_task_at_the_bar(self):
        self.assertEqual(vg.task_size_errors(self.task()), [])
        self.assertEqual(vg.task_size_errors(self.task(tags=('long-thread', 'large-feature'))), [])

    def test_too_few_checks_or_regression_checks(self):
        self.assertEqual(vg.task_size_errors(self.task(checks=29)),
                         ['29 check(s), fewer than 30: every check counts (build, boot, probes, judges)'])
        errs = vg.task_size_errors(self.task(checks=30, still=9))
        self.assertEqual(len(errs), 1)
        self.assertTrue(errs[0].startswith('9 regression check(s) (required probes in still_works), fewer than 10'))

    def test_an_optional_or_judged_keep_is_no_regression_check(self):
        t = self.task()
        keeps = t['milestones'][1]['checks']
        keeps[0]['required'] = False
        keeps[1].update(kind='judge')
        self.assertEqual(len(vg.regression_checks(t)), 8)
        self.assertEqual(len(vg.task_checks(t)), 30)

    def test_a_large_feature_is_a_feature(self):
        errs = vg.task_size_errors(self.task(tags=('long-thread', 'large-feature'), kind='bug_fix'))
        self.assertEqual(errs, ["tagged large-feature but seed.kind is 'bug_fix': a large feature is a \"feature\""])

    def test_a_game_carries_a_large_feature(self):
        self.assertEqual(vg.large_task_errors({'a': ['long-thread', 'large-feature'], 'b': ['long-thread']}), [])
        self.assertEqual(len(vg.large_task_errors({'a': ['long-thread'], 'b': []})), 1)
        self.assertEqual(vg.large_task_errors({}), [])

    def test_errors_now_warnings_for_a_game_made_before(self):
        thin = self.task(checks=20, still=3)
        for mode, sev in (('reject', 'error'), ('warn', 'warning')):
            with unittest.mock.patch.dict(vg.OPTS, task_bar=mode):
                rep = vg.Report()
                vg.report_task_bar(rep, 'tasks', 't', vg.task_size_errors(thin))
                self.assertEqual([s for s, _a, _m in rep.items], [sev, sev])


class Units(unittest.TestCase):
    """The validator's rules on their own, without a repo."""

    def test_thread_definitions(self):
        """The seven systems a game file falls into; a step (the creation's record), an .import, a .uid, the AutoPlay
        drop-in or the task probe is no game file, though a step's lines are code lines."""
        for path, system in (('game/hero.gd', 'code'), ('game/ui/Hud.GD', 'code'), ('project.godot', 'config'),
                             ('addons/dialogue/plugin.cfg', 'addon'), ('addons/dialogue/dialogue.gd', 'addon'),
                             ('scenes/Yard.tscn', 'scene'), ('scenes/baked/Yard.scn', 'scene'),
                             ('assets/shaders/glow.gdshader', 'material'), ('assets/shaders/noise.gdshaderinc', 'material'),
                             ('assets/art/Crate.PNG', 'material'), ('assets/icon.svg', 'material'),
                             ('assets/materials/bulb.tres', 'data'), ('assets/data/waves.csv', 'data'),
                             ('game/levels.json', 'data'), ('assets/audio/hit.wav', 'asset'),
                             ('assets/models/crate.glb', 'asset'), ('assets/fonts/ui.ttf', 'asset')):
            self.assertEqual(vg.thread_system(path), system, path)
            self.assertIsNotNone(vg.GAME_FILE.search(path), path)
        for path in ('steps/build_yard.gd', 'game/hero.gd.uid', 'assets/art/crate.png.import', 'workflow.jsonl',
                     'Docs/Design.md', 'Scripts/godot.ps1', 'addons/autoplay/autoplay.gd',
                     'addons/task_probe/task_probe.gd', 'export_presets.cfg', 'Platform.json', 'gameplay/notes.md'):
            self.assertIsNone(vg.GAME_FILE.search(path), path)
        numstat = ('40\t0\tsteps/build_yard.gd\n1\t0\tsteps/build_yard.gd.uid\n'
                   '9\t3\tscenes/Yard.tscn\n-\t-\tassets/art/crate.png\n30\t0\tassets/third_party/pack/pack.gd\n'
                   '25\t5\tgame/hero.gd\n')
        self.assertEqual(vg.thread_size(numstat), (40 + 25 + 5, 3))   # code, scene, material

    def test_task_bar(self):
        """A game's bar: at least 5 tasks, at least 4 of them hard; the others may be medium (what a task that names
        none is)."""
        hard = {f't{i}': 'hard' for i in range(5)}
        self.assertEqual(vg.task_bar_errors(hard), [])
        self.assertEqual(vg.task_bar_errors(dict(hard, t0='medium')), [])   # 4 hard + 1 medium
        self.assertEqual(vg.task_bar_errors(dict(hard, t0=None)), [])
        self.assertEqual(vg.task_bar_errors(dict({f'm{i}': 'medium' for i in range(6)}, t0='hard', t1='hard', t2='hard',
                                                 t3='hard')), [])           # 10 tasks: 4 hard + 6 medium
        self.assertEqual(vg.task_bar_errors(dict(hard, t4='medium', t1=None)),   # 3 hard + 2 medium
                         ['3 hard task(s): a game needs at least 4 hard tasks (medium: t1, t4); the others may be medium'])
        self.assertEqual(vg.task_bar_errors({f't{i}': 'hard' for i in range(4)}), ['4 task(s): a game ships at least 5'])
        self.assertEqual(vg.task_bar_errors({'t0': 'hard', 't1': 'hard'}),
                         ['2 task(s): a game ships at least 5',
                          '2 hard task(s): a game needs at least 4 hard tasks; the others may be medium'])
        self.assertEqual(vg.task_bar_errors(dict(hard, t0='easy')), [])   # an easy task is thread_errors' finding
        self.assertEqual(vg.task_bar_errors(dict(hard, t0='trivial')), ['t0: difficulty \'trivial\': a task is "hard"'])
        self.assertEqual(vg.thread_errors({'difficulty': 'easy'}, 3)[0],
                         'difficulty \'easy\': a task is "hard" or "medium" (a game needs at least 4 "hard")')
        self.assertTrue(any("difficulty 'easy'" in e for e in vg.thread_errors({'difficulty': 'easy'}, 3)))

    def test_game_paths(self):
        """The git pathspecs that count a thread's game files and commits (GAME_PATHS) name exactly the files GAME_FILE
        matches, which the systems and thread-stats.py count: no step, no .import, no .uid, any name."""
        tmp = tempfile.mkdtemp(prefix='ggfp')
        self.addCleanup(shutil.rmtree, tmp, onerror=onerror)
        git(tmp, 'init', '-q')
        paths = ['game/hero.gd', 'game/hero.gd.uid', 'steps/build_yard.gd', 'steps/build_yard.gd.uid',
                 'scenes/Yard.tscn', 'scenes_old/Keep.tscn', 'assets/Données/Carte été.tres',
                 'assets/Store Pack/Sky Box.png', 'assets/Store Pack/Sky Box.png.import', 'addons/dialogue/plugin.cfg',
                 'addons/autoplay/autoplay.gd', 'addons/autoplay_extra/keep.gd', 'addons/task_probe/task_probe.gd',
                 'project.godot', 'project.godot.bak', 'export_presets.cfg', 'Scripts/godot.ps1', 'Docs/Design.md',
                 'workflow.jsonl', 'icon.svg']
        blob = git(tmp, 'hash-object', '-w', '--stdin', input=b'')
        git(tmp, 'update-index', '-z', '--index-info', input=''.join(f'100644 {blob}\t{p}\0' for p in paths).encode())
        listed = git(tmp, '-c', 'core.quotepath=off', 'ls-files', '-z', '--', *vg.GAME_PATHS).split('\0')
        self.assertEqual(sorted(p for p in listed if p), sorted(p for p in paths if vg.GAME_FILE.search(p)))
        self.assertIn('addons/autoplay_extra/keep.gd', listed)

    def test_what_a_run_would_refuse(self):
        """What the probe or the checker refuses at run time (or stops on) is refused when the task is written."""
        def errs(measure, play='look', expect=None):
            c = {'name': 'p', 'kind': 'probe', 'describe': 'x', 'play': play, 'measure': measure,
                 'expect': expect or {'op': '>=', 'calibrate': 0.5}}
            return ' | '.join(vg.task_semantic_errors(task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [c]}])))
        self.assertIn('a screen rect is [x0, y0, x1, y1] with x0 < x1 and y0 < y1',
                      errs({'probe': 'screen', 'rect': [0.75, 0.25, 0.25, 0.75], 'field': 'luminance'}))
        dist = {'probe': 'player', 'field': 'dist', 'agg': 'min'}
        self.assertIn("a player measure's dist is the distance to its `to` point, which it lacks", errs(dist))
        self.assertEqual(errs(dict(dist, to={'xyz': [0, 0, 0]})), '')
        self.assertIn('`to_angle` or `to_axis`, not both',
                      errs({'probe': 'camera', 'field': 'yaw', 'to_angle': 90, 'to_axis': 0}, expect={'op': '<=', 'value': 5}))
        look = {'probe': 'player', 'field': 'y', 'agg': 'min'}
        self.assertIn('play fire: res://scenes/../X.tscn has a "." or ".." part',
                      errs(look, {'name': 'fire', 'seconds': 5, 'scene': 'res://scenes/../X.tscn'},
                           {'op': '>=', 'value': 0}))
        self.assertIn('play_scene: res://../X.tscn has a "." or ".." part', ' '.join(vg.task_semantic_errors(
            task('a' * 40, 'b' * 40, play_scene='res://../X.tscn'))))
        self.assertEqual(errs(look, {'name': 'fire', 'seconds': 5, 'scene': 'res://scenes/Hero.v2/Road..tscn'},
                              {'op': '>=', 'value': 0}), '', 'dots inside a name are a name')
        # an empty part: the schema's pattern lets these through, the engine opens no such scene
        for path in ('res://scenes//X.tscn', 'res:///X.tscn'):
            self.assertIn(f'play_scene: {path} has an empty part', ' '.join(vg.task_semantic_errors(
                task('a' * 40, 'b' * 40, play_scene=path))))
            self.assertIn(f'play fire: {path} has an empty part',
                          errs(look, {'name': 'fire', 'seconds': 5, 'inputs': [{'t': 1, 'scene': path}]},
                               {'op': '>=', 'value': 0}))
        height = {'probe': 'player', 'field': 'y', 'window': [0, 1], 'at': [5.0]}
        self.assertIn('`window` or `at`, not both', errs(height, expect={'op': '>=', 'value': 0}))
        self.assertEqual(errs(dict(height, at=None), expect={'op': '>=', 'value': 0}), '')
        literal = {'op': '>=', 'value': 1}
        for measure in ({'probe': 'log', 'pattern': '([unclosed'}, {'probe': 'widgets', 'select': {'text': '[a'}},
                        {'probe': 'objects', 'select': {'name': 'Hud'}, 'field': 'prop:label', 'match': '(', 'of': 'first'}):
            self.assertIn("isn't a regular expression", errs(measure, expect=literal), measure)
        for player in ({'player': True}, {'tag': 'Hero', 'near': {'point': {'player': True}, 'radius': 2}}):
            self.assertIn('player: this select says which object the player is',
                          ' '.join(vg.task_semantic_errors(task('a' * 40, 'b' * 40, player=player))), player)
        self.assertEqual(vg.task_semantic_errors(task('a' * 40, 'b' * 40, player={
            'tag': 'Hero', 'near': {'point': {'camera': True, 'forward': 2}, 'radius': 9}})), [])
        absent = {'name': 'clean', 'kind': 'log_absent', 'pattern': 'Exception('}
        self.assertIn("'Exception(' isn't a regular expression",
                      ' '.join(vg.task_semantic_errors(task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [absent]}]))))

    def test_task_rules(self):
        """The rules beyond the schema the other tests leave out: task plays, the ui measure's own rules, a threshold
        from the start, a start that doesn't build, judges, check names and needs, and a task without a required
        probe."""
        def errs(*checks, **over):
            t = task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': list(checks)}], **over)
            return ' | '.join(vg.task_semantic_errors(t))

        def probe(measure, play='look', expect=None, name='p'):
            return {'name': name, 'kind': 'probe', 'describe': 'x', 'play': play, 'measure': measure,
                    'expect': expect or {'op': '>=', 'value': 1}}
        x, near = {'probe': 'player', 'field': 'x'}, {'point': {'xyz': [0, 0, 0]}, 'radius': 1}
        key, wait = {'t': 5, 'key': '<Keyboard>/w', 'press': True}, {'t': 1, 'wait': 200}
        line = {'from': {'xyz': [0, 0, 0]}, 'to': {'xyz': [0, 0, 5]}, 'radius': 0.5}
        for check, said in (
                (probe({'probe': 'ground', 'field': 'hits', 'xz': [0, 0]}), 'check p: a ground measure at a point reads'),
                (probe({'probe': 'ground', 'field': 'hit', 'box': [0, 0, 1, 1]}), 'check p: a ground measure over a box'),
                (probe({'probe': 'ground', 'field': 'hits', 'box': [10, 0, 0, 10]}),
                 'check p: a ground box is [x0, z0, x1, z1] with x0 < x1 and z0 < z1'),
                (probe({'probe': 'ground', 'field': 'height'}), 'check p: a ground measure takes a point `xz` or a `box`'),
                (probe(x, {'name': 'look_about', 'seconds': 5, 'inputs': [{'t': 4, 'move': [100, 0], 'over': 2}]}),
                 'check p: play look_about has a mouse move that ends after the play (5 s)'),
                (probe({'probe': 'drawn', 'field': 'drawn'}), 'check p: a drawn measure takes `near` (a point) or a `line`'),
                (probe({'probe': 'drawn', 'field': 'reach', 'near': near}), 'check p: a drawn measure near a point reads'),
                (probe({'probe': 'drawn', 'field': 'drawn', 'line': line, 'near': near}), 'one of them'),
                (probe({'probe': 'drawn', 'field': 'motion', 'line': line}), 'check p: a drawn measure along a line reads'),
                (probe(x, {'name': 'drive', 'seconds': 10}), "check p: a task play can't be named drive"),
                (probe(x, {'name': 'fire', 'seconds': 5, 'inputs': [key]}),
                 'check p: play fire has an input at or after its end (5 s)'),
                (probe(x, {'name': 'fire', 'seconds': 60, 'inputs': [wait, dict(wait, t=2)]}),
                 'check p: play fire waits 400 s in all, more than 300 s'),
                (probe(x, {'name': 'fire', 'seconds': 9, 'inputs': [{'t': 1, 'view': [95, 0]}]}),
                 'check p: play fire has a view [95, 0]'),
                (probe(x, {'name': 'fire', 'seconds': 9, 'inputs': [{'t': 1, 'shot': 'a'}, {'t': 2, 'shot': 'a'}]}),
                 'check p: play fire names a shot twice'),
                (probe({'probe': 'ui', 'field': 'count', 'select': {'rect': [0.5, 0, 0.2, 1]}}),
                 'check p: a ui select rect is [x0, y0, x1, y1] with x0 < x1 and y0 < y1'),
                (probe({'probe': 'ui', 'field': 'count', 'select': {'kind': 'box', 'text': 'x'}}),
                 "check p: a ui select's `text` picks text elements"),
                (probe({'probe': 'ui', 'field': 'text'}), 'check p: a ui measure takes `match` exactly when its field is text'),
                (probe({'probe': 'ui', 'field': 'signature', 'agg': 'max'}),
                 'check p: a ui signature is read with `agg` changes, any, all or count'),
                (probe(x, expect={'op': '==', 'calibrate': 1}), 'check p: == and != take a literal value'),
                (probe(x, expect={'op': '>=', 'start_plus': 1}), 'check p sets its threshold from the start')):
            self.assertIn(said, errs(check, seed=None) if 'from the start' in said else errs(check), said)
        self.assertIn("check p calibrates against a reference the task's seed doesn't name",
                      errs(probe(x, expect={'op': '>=', 'calibrate': 1}), seed={'game': SLUG, 'commit': 'a' * 40,
                                                                               'kind': 'feature'}))
        rubric = [{'key': 'k', 'criterion': 'c'}]
        broken = {'name': 'b', 'kind': 'build', 'fails_at_start': True}
        before = {'name': 'j', 'kind': 'judge', 'question': 'q', 'rubric': rubric, 'before': True}
        said = errs(broken, probe(x, expect={'op': '>=', 'start_plus': 1}), before)
        self.assertIn("check p: its threshold is relative to the start (start_plus), but the start doesn't build "
                      '(b: fails_at_start)', said)
        self.assertIn("check j compares with the start (before: true), but the start doesn't build", said)
        said = errs({'name': 'c', 'kind': 'code_judge', 'question': 'q', 'rubric': rubric}, before,
                    dict(before, name='r', before=False, reference=True), seed=None)
        for what in ('check c: a code judge needs seed.reference', 'check j: a before/after judge needs a seed',
                     'check r: a reference judge needs seed.reference'):
            self.assertIn(what, said)
        menu = {'name': 'menu', 'seconds': 6, 'inputs': [{'t': 1, 'key': '<Keyboard>/u', 'press': True}]}
        shown = dict(before, before=False, plays=[menu])
        self.assertEqual(errs(probe(x, menu), shown, dict(shown, name='k', shots=20)), '')
        self.assertEqual(errs(dict(shown, plays=[dict(menu, name=f'm{i}') for i in range(4)])), '')
        for check, said in (
                (dict(shown, plays=[menu, menu]), 'judge check j names a play twice'),
                (dict(shown, plays=[dict(menu, name='look')]), "check j: a task play can't be named look"),
                (dict(shown, plays=[dict(menu, seconds=5, inputs=[key])]), 'check j: play menu has an input at or after'),
                (dict(shown, plays=[dict(menu, args=['--headless'])]), "check j: a task play can't set -headless"),
                (dict(shown, plays=[dict(menu, scene='res://../A.tscn')]), 'check j: play menu: res://../A.tscn has'),
                (dict(shown, plays=[dict(menu, inputs=[{'t': 1, 'teleport_to': {
                    'tag': 'Ore', 'near': dict(near, y_min=5, y_max=1)}}])]), 'check j: a near band has y_min < y_max'),
                (dict(before, before=False, shots=8), 'judge check j sets shots but names no play of its own'),
                (dict(shown, plays=[menu, dict(menu, name='m2')], shots=11),
                 "judge check j asks 2 plays of 11 screenshots: more than a judge's 20"),
                (dict(shown, plays=[dict(menu, name=f'm{i}') for i in range(4)], shots=6), "more than a judge's 20")):
            self.assertIn(said, errs(check), said)
        self.assertIn('check j: task play menu differs from another play of that name',
                      errs(probe(x, menu), dict(shown, plays=[dict(menu, seconds=9)])))
        self.assertIn('check p: task play menu differs from another play of that name',
                      errs(shown, probe(x, dict(menu, seconds=9))))
        coin = dict(shown, plays=[dict(menu, inputs=[{'t': 1, 'teleport_to': {'name': 'Coin*'}}])])
        t = task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [coin]}])
        self.assertIn('play menu: teleport_to {"name": "Coin*"} goes to the nearest', ' | '.join(vg.task_warnings(t)))
        ok = lambda v: list(vg.check_schema(v, vg.SCHEMAS['game-task']['$defs']['Judge'], vg.SCHEMAS['game-task']))  # noqa: E731
        self.assertEqual(ok(dict(shown, shots=20)), [])
        for bad in (dict(shown, shots=1), dict(shown, shots=21), dict(shown, shots=7.5), dict(shown, plays=['look']),
                    dict(shown, plays=[dict(menu, name=f'm{i}') for i in range(5)])):
            self.assertNotEqual(ok(bad), [], bad)
        said = errs(probe(x), probe(x), dict(broken, name='q', needs=['p', 'z']))
        self.assertIn('check p is named twice', said)
        self.assertIn("check q needs ['z'], which come later or do not exist", said)
        t = task('a' * 40, 'b' * 40)
        for c in (c for m in t['milestones'] for c in m['checks'] if c['kind'] == 'probe'):
            c['required'] = False
        rep = vg.Report()
        vg.check_task(rep, 'repo: Tasks', 'x', t, SLUG, None)
        self.assertIn("x: no required probe check: pass/fail must be deterministic (a seen probe is a model's reading, "
                      'a visual check) (godot-write-tasks section 5)', errors(rep))

    def test_importing_the_validator_reads_no_file(self):
        """The format and the schemas are read when first asked for: the module can be imported where they aren't."""
        code = (
            "import importlib.util, json, sys\n"
            "opened = []\n"
            "sys.addaudithook(lambda event, args: opened.append(str(args[0])) if event == 'open' else None)\n"
            f"spec = importlib.util.spec_from_file_location('validate_game', {os.path.join(TOOLS, 'validate-game.py')!r})\n"
            "vg = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(vg)\n"
            "at_import = [p for p in opened if not p.endswith(('.py', '.pyc'))]\n"
            "del opened[:]\n"
            "engine = vg.SCHEMAS['game-task']['properties']['engine']['const']\n"
            "names = sorted(vg.SCHEMAS)\n"
            "first = [p for p in opened if p.endswith('.json')]\n"
            "kept = vg.SPEC['repo'] is vg.SPEC['repo'] and vg.SCHEMAS['game-task'] is vg.SCHEMAS['game-task']\n"
            "print(json.dumps([at_import, engine, names, [p.replace(chr(92), '/').rsplit('/', 1)[-1] for p in first],\n"
            "                  len(vg.SPEC) > 3, kept, len([p for p in opened if p.endswith('.json')])]))\n")
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        at_import, engine, names, first, whole, kept, opens = json.loads(r.stdout)
        self.assertEqual(at_import, [], 'importing the module opened a file')
        self.assertEqual(engine, 'godot-4.7')
        self.assertEqual(names, ['assets-manifest', 'dataset-manifest', 'game-task', 'replay-report', 'workflow-row'])
        self.assertEqual(first, ['game-task.schema.json'], 'only the schema asked for is read')
        self.assertTrue(whole and kept)
        self.assertEqual(opens, 2, 'each file is read once: the schema, then the format')
    def test_play_after(self):
        """A task play's `after`: task plays of the task, named once, never itself, no cycle, and of two named
        together one runs after the other, in either order."""
        def reads(name, after=None):
            play = {'name': name, 'seconds': 10}
            return {'kind': 'probe', 'name': name, 'play': dict(play, after=after) if after else play}
        ok = [reads('one'), reads('two', ['one']), reads('three', ['two', 'one'])]
        self.assertEqual(vg.play_after_errors(ok), [])
        for checks, said in (
                ([reads('one', ['none'])], 'runs after none, which is no task play of the task'),
                ([reads('one', ['look'])], 'runs after look, which is no task play of the task'),
                ([reads('one', ['one'])], 'names itself in its after'),
                ([reads('one'), reads('two', ['one', 'one'])], 'task play two names one twice in its after'),
                ([reads('one', ['two']), reads('two', ['one'])], 'a cycle'),
                ([reads('one'), reads('two'), reads('three', ['one', 'two'])], 'neither runs after the other')):
            self.assertTrue(any(said in e for e in vg.play_after_errors(checks)), (said, vg.play_after_errors(checks)))
        judged = [reads('reads', ['shown']), {'kind': 'judge', 'name': 'j', 'plays': [{'name': 'shown', 'seconds': 10}]}]
        self.assertEqual(vg.play_after_errors(judged), [])   # a judge's own play
        for bad in ([], ['Writes'], ['a'] * 9, 'writes'):
            t = task('a' * 40, 'b' * 40)
            t['milestones'][2]['checks'][1]['play']['after'] = bad
            self.assertNotEqual(list(vg.check_schema(t, vg.SCHEMAS['game-task'])), [], bad)

    def test_touches(self):
        """A touch ends inside its play, and a finger stays up TOUCH_GAP before it goes down again; touches of
        different fingers may overlap."""
        def errs(*inputs, seconds=10):
            c = {'name': 'p', 'kind': 'probe', 'describe': 'x', 'measure': {'probe': 'player', 'field': 'x'},
                 'expect': {'op': '>=', 'value': 1}, 'play': {'name': 'thumbs', 'seconds': seconds, 'inputs': list(inputs)}}
            t = task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [c]}])
            self.assertEqual(list(vg.check_schema(t, vg.SCHEMAS['game-task'])), [], inputs)
            return vg.task_semantic_errors(t)
        stick = {'t': 1, 'drag': [[0.2, 0.8], [0.3, 0.7]], 'over': 0.5, 'hold': 4}
        jump = {'t': 2, 'tap': {'widget': 'JumpButton'}, 'finger': 1}
        self.assertEqual(errs(stick, jump, {'t': 6, 'tap': [0.5, 0.5]}), [])   # two thumbs; finger 0 again after it lifts
        self.assertEqual(errs({'t': 1, 'tap': [0.5, 0.5]}, {'t': 1.1, 'tap': [0.5, 0.5]}), [])   # the gap itself
        self.assertEqual(errs(stick, {'t': 3, 'tap': [0.5, 0.5]}),
                         ['check p: play thumbs puts finger 0 down at 3 s, less than 0.1 s after it lifts (5.5 s): give '
                          'the second touch another finger, or start it later'])
        self.assertEqual(errs({'t': 1, 'tap': [0.5, 0.5]}, {'t': 1.05, 'tap': [0.5, 0.5]})[0][:50],
                         'check p: play thumbs puts finger 0 down at 1.05 s,')
        self.assertEqual(errs(dict(stick, hold=9)), ['check p: play thumbs has a touch that ends after the play (10 s)'])
        self.assertEqual(errs({'t': 9, 'tap': [0.5, 0.5], 'hold': 2}),
                         ['check p: play thumbs has a touch that ends after the play (10 s)'])
        self.assertEqual(errs({'t': 3, 'key': '<Keyboard>/escape', 'press': True}), [])   # the back button is a key

    def test_a_play_lasts_up_to_1200_s(self):
        """A task play lasts 5 to 1200 s (the the grader's), and every time in it goes up to 1200 s: an
        input's `t`, a hold, a move's or a drag's `over`, a measure's `at` and an event's `within`; a wait stays 300 s
        in all. One second past is refused, and so is anything that ends after the play."""
        def errs(seconds, inputs, at=None, since=None):
            measure = {'probe': 'player', 'field': 'x', 'agg': 'max'}
            if at is not None:
                measure['at'] = at
            if since is not None:
                measure['since'] = since
            c = {'name': 'p', 'kind': 'probe', 'describe': 'x', 'measure': measure, 'expect': {'op': '>=', 'value': 1},
                 'play': {'name': 'long_run', 'seconds': seconds, 'inputs': inputs}}
            t = task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [c]}])
            return list(vg.check_schema(t, vg.SCHEMAS['game-task'])) + vg.task_semantic_errors(t)
        gate = {'probe': 'widgets', 'select': {'name': 'Gate'}, 'field': 'count'}
        longest = [{'t': 0, 'tap': [0.5, 0.5], 'hold': 1199}, {'t': 1, 'drag': [[0.2, 0.8], [0.3, 0.7]], 'over': 900,
                                                                'hold': 299, 'finger': 1},
                   {'t': 2, 'move': [100, 0], 'over': 1198}, {'t': 3, 'teleport': [0, 0, 0], 'hold': 1197},
                   {'t': 4, 'pin': {'name': 'Crate'}, 'hold': 1196}, {'t': 5, 'teleport_to': {'name': 'Crate'},
                                                                      'hold': 1195},
                   {'t': 6, 'wait': 300}, {'t': 1150, 'shot': 'late', 'when': {
                       'measure': gate, 'expect': {'op': '>=', 'value': 1}, 'within': 1200}},
                   {'t': 1199.9, 'key': '<Keyboard>/w', 'press': False}]
        self.assertEqual(errs(1200, longest, at=[0, 600, 1200],
                              since={'measure': gate, 'expect': {'op': '>=', 'value': 1}, 'within': 1200}), [])
        self.assertNotEqual(errs(1201, []), [], 'a play of 1201 s')
        self.assertNotEqual(errs(1200, [], at=[1201]), [], 'an `at` past 1200 s')
        self.assertNotEqual(errs(1200, [], since={'measure': gate, 'expect': {'op': '>=', 'value': 1}, 'within': 1201}),
                            [], 'a within past 1200 s')
        for row in ({'t': 1200.5, 'key': '<Keyboard>/w', 'press': True}, {'t': 1, 'tap': [0.5, 0.5], 'hold': 1201},
                    {'t': 1, 'drag': [[0.2, 0.8], [0.3, 0.7]], 'over': 1201}, {'t': 1, 'move': [1, 0], 'over': 1201},
                    {'t': 1, 'teleport': [0, 0, 0], 'hold': 1201}, {'t': 1, 'pin': {'name': 'Crate'}, 'hold': 1201},
                    {'t': 1, 'wait': 301}, {'t': 1, 'shot': 'late', 'when': {
                        'measure': gate, 'expect': {'op': '>=', 'value': 1}, 'within': 1201}}):
            self.assertNotEqual(errs(1200, [row]), [], row)
        self.assertNotEqual(errs(1200, [{'t': 1199, 'tap': [0.5, 0.5], 'hold': 2}]), [], 'a touch that ends after it')
        self.assertNotEqual(errs(1200, [{'t': 1199, 'move': [1, 0], 'over': 2}]), [], 'a move that ends after it')
        self.assertNotEqual(errs(1200, [{'t': 1, 'wait': 200}, {'t': 2, 'wait': 101}]), [], 'waits over 300 s in all')

    def test_an_optional_click(self):
        """A widget click or tap may say `"optional": true` for a control shown only in some states."""
        def schema_errs(*inputs):
            c = {'name': 'p', 'kind': 'probe', 'describe': 'x', 'measure': {'probe': 'player', 'field': 'x'},
                 'expect': {'op': '>=', 'value': 1}, 'play': {'name': 'menu', 'seconds': 10, 'inputs': list(inputs)}}
            t = task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [c]}])
            return list(vg.check_schema(t, vg.SCHEMAS['game-task']))
        self.assertEqual(schema_errs({'t': 2, 'widget': 'Confirm', 'click': True, 'optional': True},
                                     {'t': 3, 'widget': 'Begin', 'click': True}), [])
        self.assertEqual(schema_errs({'t': 2, 'tap': {'widget': 'Confirm'}, 'optional': True}), [])
        for bad in ({'t': 2, 'widget': 'Confirm', 'click': True, 'optional': False},
                    {'t': 2, 'widget': 'Confirm', 'click': True, 'optional': 'yes'},
                    {'t': 2, 'key': '<Keyboard>/w', 'press': True, 'optional': True},
                    {'t': 2, 'tap': [0.5, 0.5], 'optional': False}):
            self.assertNotEqual(schema_errs(bad), [], bad)

    @staticmethod
    def _input_errs(*inputs, **play):
        c = {'name': 'p', 'kind': 'probe', 'describe': 'x', 'measure': {'probe': 'player', 'field': 'x'},
             'expect': {'op': '>=', 'value': 1}, 'play': dict({'name': 'menu', 'seconds': 10, 'inputs': list(inputs)},
                                                               **play)}
        t = task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [c]}])
        return list(vg.check_schema(t, vg.SCHEMAS['game-task']))

    def test_a_widget_by_the_text_the_screen_shows(self):
        """A widget click and a touch on a widget name a button by its caption exactly as shown, in any language,
        spaces and punctuation included: 1 to 120 characters, none of them a control character."""
        for text in ('开始游戏', '设置 · 声音', '  AGAIN!', 'Nouvelle partie…', 'はい', '확인', 'New game?', 'x' * 120):
            self.assertEqual(self._input_errs({'t': 2, 'widget': text, 'click': True},
                                              {'t': 3, 'tap': {'widget': text}}), [], text)
        for text in ('', 'x' * 121, 'Line\nbreak', 'Tab\there', 'bell\x07', 'del\x7f'):
            self.assertNotEqual(self._input_errs({'t': 2, 'widget': text, 'click': True}), [], text)
            self.assertNotEqual(self._input_errs({'t': 2, 'tap': {'widget': text}}), [], text)

    def test_a_disabled_click(self):
        """A widget click or tap may say `"disabled": true` for a button disabled by design."""
        self.assertEqual(self._input_errs({'t': 2, 'widget': 'Locked Door', 'click': True, 'disabled': True}), [])
        self.assertEqual(self._input_errs({'t': 2, 'tap': {'widget': 'Locked'}, 'disabled': True}), [])
        for bad in ({'t': 2, 'widget': 'Locked', 'click': True, 'disabled': False},
                    {'t': 2, 'widget': 'Locked', 'click': True, 'disabled': 'yes'},
                    {'t': 2, 'key': '<Keyboard>/w', 'press': True, 'disabled': True},
                    {'t': 2, 'tap': [0.5, 0.5], 'disabled': False}):
            self.assertNotEqual(self._input_errs(bad), [], bad)

    def test_a_fresh_play(self):
        """A task play may say `"fresh": true` (it starts with the game's saved data cleared, as every play without
        `after` does), only true, and never with `after`; two plays of a name differ when one says it."""
        self.assertEqual(self._input_errs(fresh=True), [])
        for bad in (False, 'yes', 1):
            self.assertNotEqual(self._input_errs(fresh=bad), [], bad)
        play = {'name': 'reads', 'seconds': 5, 'fresh': True}
        self.assertEqual(vg.task_play_errors('p', play, {}), [])
        self.assertEqual(vg.task_play_errors('p', dict(play, after=['writes']), {}),
                         ["check p: play reads is fresh (it starts with the game's save state cleared) and runs after "
                          "other plays (it starts on what they saved): name one or the other"])
        self.assertEqual(vg.task_play_errors('p', dict(play, fresh=None, after=['writes']), {}), [])
        seen = {}
        vg.task_play_errors('p', {'name': 'reads', 'seconds': 5}, seen)
        self.assertEqual(vg.task_play_errors('q', play, seen), ['check q: task play reads differs from another play of '
                                                                 'that name'])

    def test_a_measures_since(self):
        """A sampled measure may say `since` (an event: a sampled measure with no window, at, agg or since of its own,
        a literal expect, `within` 0-1200 s); log and seen take none, and the event's measure keeps a measure's rules."""
        gate = {'probe': 'objects', 'select': {'name': 'Gate'}, 'field': 'count'}

        def errs(since, measure=None):
            c = {'name': 'p', 'kind': 'probe', 'describe': 'x', 'play': 'look', 'expect': {'op': '>=', 'value': 1},
                 'measure': dict(measure or {'probe': 'player', 'field': 'y', 'window': [0, 2], 'agg': 'delta'},
                                 since=since)}
            t = task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [c]}])
            return list(vg.check_schema(t, vg.SCHEMAS['game-task'])) + vg.probe_errors(c, {'commit': 'a'}, 'b', {})
        good = {'measure': gate, 'expect': {'op': '>=', 'value': 1}}
        self.assertEqual(errs(good), [])
        self.assertEqual(errs(dict(good, within=12.5)), [])
        self.assertEqual(errs(dict(good, within=1200)), [])
        for bad in (dict(good, within=0), dict(good, within=1201), {'measure': gate},
                    dict(good, expect={'op': '>=', 'calibrate': 0.5}), dict(good, extra=1)):
            self.assertNotEqual(errs(bad), [], bad)
        self.assertNotEqual(errs(good, {'probe': 'log', 'pattern': 'x'}), [], 'a log measure has no since')
        said = errs({'measure': {'probe': 'log', 'pattern': 'x'}, 'expect': {'op': '>=', 'value': 1}})
        self.assertEqual(said, ['check p: its since: its measure is read from samples of the play, so it is one the '
                                'probe samples (never log or seen, nor audio sounds or repeats)'])
        said = errs({'measure': dict(gate, window=[0, 1], agg='max'), 'expect': {'op': '>=', 'value': 1}})
        self.assertEqual(said, ['check p: its since: its measure takes no window, agg of its own: the event is the '
                                'first moment its reading meets its expect'])
        self.assertTrue(any('never a literal' in e for e in errs(
            {'measure': {'probe': 'screen', 'field': 'luminance'}, 'expect': {'op': '>', 'value': 0.2}})),
            'a screen reading is never compared with a literal, in an event too')
        self.assertEqual(errs({'measure': {'probe': 'ui', 'select': {'kind': 'text'}, 'field': 'text',
                                           'match': '^WIN$'}, 'expect': {'op': '>=', 'value': 1}}), [])

    def test_a_shots_when(self):
        """A `shot` input may say `when` (an event the probe reads every frame: ui count or text, widgets count or
        visible, objects count, x, y, z, active, hidden or a prop: member; no ui rect, no to_angle or to_axis, no lit
        part); no other input takes it."""
        def errs(when, shot=True):
            row = {'t': 1, 'shot': 'win', 'when': when} if shot else {'t': 1, 'key': '<Keyboard>/w', 'press': True,
                                                                         'when': when}
            c = {'name': 'p', 'kind': 'probe', 'describe': 'x', 'measure': {'probe': 'player', 'field': 'x'},
                 'expect': {'op': '>=', 'value': 1}, 'play': {'name': 'menu', 'seconds': 10, 'inputs': [row]}}
            t = task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [c]}])
            return list(vg.check_schema(t, vg.SCHEMAS['game-task'])) + vg.probe_errors(c, {'commit': 'a'}, 'b', {})

        def event(**measure):
            return {'measure': measure, 'expect': {'op': '>=', 'value': 1}, 'within': 3}
        for good in (event(probe='widgets', select={'name': 'Banner'}, field='count'),
                     event(probe='widgets', select={'name': 'Banner'}, field='visible', of='any'),
                     event(probe='ui', select={'kind': 'text'}, field='text', match='^WIN$'),
                     event(probe='objects', select={'name': 'Events'}, field='prop:score', of='max'),
                     event(probe='objects', select={'tag': 'coin'}, field='y', of='max')):
            self.assertEqual(errs(good), [], good)
        reads = ("check p: play menu: shot win's when: the probe reads a shot's event itself every frame, so it reads "
                 'ui count or text, widgets count or visible, or objects count, x, y, z, active, hidden or a prop: '
                 'member')
        self.assertEqual(errs(event(probe='player', field='y')), [reads])
        self.assertEqual(errs(event(probe='widgets', select={'name': 'Bar'}, field='percent')), [reads])
        self.assertEqual(errs(event(probe='ui', select={'kind': 'text', 'rect': [0, 0, 0.5, 0.5]}, field='text',
                                    match='x')),
                         ["check p: play menu: shot win's when: the probe reads a shot's event from the UI's Controls, "
                          'never the frame, so its ui select takes no rect'])
        self.assertIn("check p: play menu: shot win's when: a shot's event asks for no lit part (has.lit): the probe "
                      'would draw it alone to tell, every frame',
                      errs(event(probe='objects', select={'name': 'Lamp', 'has': {'lit': True}}, field='count')))
        self.assertIn("check p: play menu: shot win's when: a shot's event takes no to_angle or to_axis",
                      errs(event(probe='objects', select={'name': 'Door'}, field='y', to_axis=0)))
        self.assertNotEqual(errs(event(probe='widgets', select={'name': 'B'}, field='count'), shot=False), [],
                            'only a shot waits for an event')

    def test_the_widgets_covered_field(self):
        c = {'name': 'p', 'kind': 'probe', 'describe': 'x', 'play': 'look', 'expect': {'op': '==', 'value': 0},
             'measure': {'probe': 'widgets', 'select': {'name': 'Buy'}, 'field': 'covered', 'of': 'max'}}
        t = task('a' * 40, 'b' * 40, milestones=[{'name': 'm', 'checks': [c]}])
        self.assertEqual(list(vg.check_schema(t, vg.SCHEMAS['game-task'])), [])

    def test_the_skills_example_task_keeps_every_rule(self):
        """The whole example task of the godot-write-tasks skill (section 9) passes the task rules with no finding, and
        keeps the rules the validator can't see from one file: one required look judge holding asked_ and keep_ items,
        at least 3 weighted outcome probes, nothing calibrated (its tuning asks are relative to the start), every
        still_works check of weight 0."""
        with open(os.path.join(REPO, 'skills', 'godot-write-tasks', 'SKILL.md'), encoding='utf-8') as f:
            text = f.read()
        block = re.search(r'## 9\. Examples.*?```json\n(.*?)\n```', text, re.S)
        t = json.loads(block.group(1))
        rep = vg.Report()
        self.assertTrue(vg.check_task(rep, 'repo: Tasks', 't', t, t['seed']['game'], None))
        self.assertEqual(rep.items, [])
        checks = {m['name']: m['checks'] for m in t['milestones']}
        judges = [(m, c) for m, cs in checks.items() for c in cs if c['kind'] == 'judge']
        self.assertEqual([c['name'] for _m, c in judges], ['looks_as_asked'])
        looks = judges[0][1]
        self.assertTrue(looks.get('required', True) and looks.get('before') and looks.get('reference'))
        keys = [r['key'] for r in looks['rubric']]
        self.assertTrue(any(k.startswith('asked_') for k in keys) and any(k.startswith('keep_') for k in keys), keys)
        outcomes = [c for m, cs in checks.items() if m != 'still_works' for c in cs
                    if c['kind'] == 'probe' and c.get('required', True) and c.get('weight', 1) > 0]
        self.assertGreaterEqual(len(outcomes), 3)
        self.assertEqual([c['name'] for c in checks['still_works'] if c.get('weight', 1) != 0], [])
        self.assertNotIn('calibrate', json.dumps(t))
        self.assertEqual((len(vg.task_checks(t)), len(vg.regression_checks(t))), (30, 10))   # the task bar

    def test_one_look_judge_marks_its_items_asked_or_keep(self):
        """The one look judge, looks_as_asked: every item asked_ or keep_; with an asked_ item it sits outside
        still_works with weight, with keep_ items only in still_works with weight 0. A task written before the merge
        (no item marked) keeps its judges, with a warning."""
        def looks(*keys, **over):
            return {'name': 'looks_as_asked', 'kind': 'judge', 'needs': ['boots_clean'], 'before': True,
                    'question': 'q', 'rubric': [{'key': k, 'criterion': 'c', 'required': True} for k in keys],
                    'plays': [{'name': 'p', 'seconds': 5}], **over}

        def findings(judge, milestone='fixed'):
            return vg.looks_judge_findings({'milestones': [{'name': milestone, 'checks': [judge]}]})

        self.assertEqual(findings(looks('asked_a', 'keep_b')), ([], []))
        self.assertEqual(findings(looks('keep_b', weight=0), 'still_works'), ([], []))
        errs, _ = findings(looks('asked_a', 'keep_b'), 'still_works')
        self.assertTrue(errs and 'has asked_ items' in errs[0], errs)
        errs, _ = findings(looks('asked_a', weight=0))
        self.assertTrue(errs and 'has asked_ items' in errs[0], errs)
        errs, _ = findings(looks('keep_b'))
        self.assertTrue(errs and 'keep_ items only' in errs[0], errs)
        errs, _ = findings(looks('asked_a', 'readable'))
        self.assertTrue(errs and 'readable are marked neither' in errs[0], errs)
        errs, _ = findings(looks('asked_a', required=False))
        self.assertTrue(errs and 'is "required": false' in errs[0], errs)
        errs, warns = findings(looks('readable'))                      # written before the merge
        self.assertEqual(errs, [])
        self.assertTrue(warns and 'marks none of its rubric items' in warns[0], warns)
        other = {'name': 'hud_kept', 'kind': 'judge', 'question': 'q', 'rubric': [{'key': 'k', 'criterion': 'c'}]}
        _, warns = vg.looks_judge_findings({'milestones': [{'name': 'fixed', 'checks': [looks('asked_a')]},
                                                           {'name': 'still_works', 'checks': [other]}]})
        self.assertTrue(any('one look judge per task' in w for w in warns), warns)

    def test_a_plays_touches_and_clicks_are_its_controls(self):
        """What a play presses (a widget click, a tap's or a drag's widget spot) and the flags it starts with."""
        play = {'name': 'p', 'seconds': 8, 'args': ['-scenario', '4', '-devmenu', '2:quest'],
                'inputs': [{'t': 1, 'widget': 'Begin Run', 'click': True}, {'t': 2, 'tap': {'widget': 'FireButton'}},
                           {'t': 3, 'drag': [{'widget': 'MoveStick'}, [0.2, 0.6]], 'over': 0.3},
                           {'t': 4, 'tap': [0.5, 0.5]}, {'t': 5, 'widget': 'Shop*', 'click': True},
                           {'t': 6, 'set': 'Health.current', 'on': {'tag': 'foe'}, 'value': 1},
                           {'t': 7, 'scene': 'res://scenes/Yard.tscn'}]}
        names, paths, controls, starts = vg.play_refs(play)
        self.assertEqual(controls, {'Begin Run', 'FireButton', 'MoveStick'})
        self.assertEqual(starts, {'-scenario', ('scenario', 4), '-devmenu'})
        self.assertEqual(names, {'Health', 'current', 'foe'})
        self.assertEqual(paths, {'scenes/Yard.tscn'})

    def test_an_events_names_count_as_the_checks(self):
        """A name an event selects by (a measure's since, a shot's when) is one the check depends on."""
        c = {'kind': 'probe', 'measure': {'probe': 'player', 'field': 'y', 'since': {
            'measure': {'probe': 'objects', 'select': {'name': 'Gate_Open'}, 'field': 'count'},
            'expect': {'op': '>=', 'value': 1}}},
             'play': {'name': 'p', 'seconds': 5, 'inputs': [{'t': 1, 'shot': 'win', 'when': {
                 'measure': {'probe': 'widgets', 'select': {'component': 'VictoryBanner'}, 'field': 'count'},
                 'expect': {'op': '>=', 'value': 1}}}]}}
        names, _ = vg.probe_names(c)
        self.assertEqual(names, {'Gate_Open', 'VictoryBanner'})

    def test_required_quality_judges(self):
        """A required judge is noted as one that should be optional, but for the judges of the brief's looks: a `judge`
        named `looks_as_asked` and a `judge` in `still_works`."""
        def judge(name, kind='judge', **over):
            return {'name': name, 'kind': kind, 'question': 'q', 'rubric': [{'key': 'k', 'criterion': 'c'}], **over}
        t = {'milestones': [
            {'name': 'done', 'checks': [judge('looks_as_asked'), judge('reads_well'), judge('optional', required=False),
                                        judge('looks_as_asked', 'code_judge')]},
            {'name': 'still_works', 'checks': [judge('hud_unchanged'), judge('code', 'code_judge')]}]}
        self.assertEqual(vg.required_quality_judges(t), ['reads_well', 'looks_as_asked', 'code'])

    def test_a_judge_names_a_play_of_its_own(self):
        """A judge with no `plays` (and no `route`) sees only the idle look and the drive, never what its rubric asks:
        a required one is an error, an optional one a warning; a code judge plays nothing and is neither."""
        def judge(name, kind='judge', **over):
            return {'name': name, 'kind': kind, 'question': 'q', 'rubric': [{'key': 'k', 'criterion': 'c'}], **over}
        own = {'name': 'open_menu', 'seconds': 6, 'inputs': [{'t': 1.0, 'key': '<Keyboard>/c', 'press': True}]}
        t = {'milestones': [{'name': 'done', 'checks': [
            judge('looks_as_asked'), judge('menu', plays=[own]), judge('route', route='Tests/route.json'),
            judge('taste', required=False), judge('code', 'code_judge')]}]}
        self.assertEqual(vg.judges_without_own_play(t), (['looks_as_asked'], ['taste']))
        t = task('a' * 40, 'b' * 40)
        t['milestones'][-1]['checks'] += [judge('looks_as_asked', weight=0), judge('taste', required=False, weight=0)]
        rep = vg.Report()
        vg.check_task(rep, 'repo: Tasks', 'x', t, SLUG, None)
        self.assertEqual([m[:71] for m in errors(rep)],
                         ["x: required judge check(s) ['looks_as_asked'] name no play of their own"])
        self.assertTrue(any(m.startswith("x: judge check(s) ['taste'] name no play of their own") for s, _a, m in
                            rep.items if s == 'warning'), rep.items)
        t['milestones'][-1]['checks'][-2]['plays'] = [own]
        rep = vg.Report()
        vg.check_task(rep, 'repo: Tasks', 'x', t, SLUG, None)
        self.assertEqual(errors(rep), [])

    def test_schema_keywords(self):
        """Every keyword the schemas use is one check_schema reads, an annotation, or the if/then/else that
        check_assets_manifest evaluates by hand (a keyword it ignored would be a rule never checked); each works."""
        read = {'type', 'required', 'properties', 'additionalProperties', 'minProperties', 'enum', 'const', 'pattern',
                'minLength', 'maxLength', 'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum', 'items',
                'minItems', 'maxItems', '$ref', 'allOf', 'anyOf', 'oneOf', 'discriminator'}
        notes = {'$schema', '$id', '$defs', '$comment', 'title', 'description', 'default', 'propertyName', 'mapping'}
        used = set()

        def walk(node, names=False):
            if isinstance(node, dict):
                for k, v in node.items():
                    used.update(() if names else (k,))
                    walk(v, not names and k in ('properties', '$defs', 'mapping'))
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        for s in vg.SCHEMAS.values():
            walk(s)
        self.assertEqual(used - read - notes - {'if', 'then', 'else'}, set())
        patterns = []

        def collect(node):
            if isinstance(node, dict):
                patterns.extend(v for k, v in node.items() if k == 'pattern' and isinstance(v, str))
                for v in node.values():
                    collect(v)
            elif isinstance(node, list):
                for v in node:
                    collect(v)
        for s in vg.SCHEMAS.values():
            collect(s)
        for p in patterns:   # what _ecma relies on: a pattern's `$` is its last character, never escaped
            self.assertTrue('$' not in p[:-1] and not p.endswith('\\$'), p)
        self.assertNotEqual(list(vg.check_schema(['-scenario\n'], vg.SCHEMAS['game-task']['properties']['play_args'],
                                                 vg.SCHEMAS['game-task'])), [])
        either = [{'type': 'string'}, {'type': 'integer'}]
        for schema, good, bad in (
                ({'type': 'integer'}, 3, True), ({'type': ['string', 'null']}, None, 3), ({'required': ['a']}, {'a': 1}, {}),
                ({'properties': {'a': {'type': 'string'}}}, {'a': 'x'}, {'a': 1}),
                ({'properties': {'a': {}}, 'additionalProperties': False}, {'a': 1}, {'b': 1}),
                ({'minProperties': 1}, {'a': 1}, {}), ({'enum': ['a', 1]}, 1, True), ({'const': True}, True, 1),
                ({'pattern': '^a+$'}, 'aa', 'ab'), ({'pattern': '^a+$'}, 'aa', 'aa\n'),   # $ ends the string
                ({'pattern': '^\\d$'}, '7', '٧'),                                  # \d is 0-9, as in ECMA-262
                ({'minLength': 1}, 'a', ''), ({'maxLength': 1}, 'a', 'ab'),
                ({'minimum': 0}, 0, -1), ({'maximum': 1}, 1, 2), ({'exclusiveMinimum': 0}, 0.5, 0),
                ({'exclusiveMaximum': 1}, 0.5, 1), ({'items': {'type': 'string'}}, ['a'], ['a', 1]),
                ({'minItems': 1}, [1], []), ({'maxItems': 1}, [1], [1, 2]),
                ({'$defs': {'S': {'type': 'string'}}, '$ref': '#/$defs/S'}, 'a', 1),
                ({'allOf': [{'minimum': 0}, {'maximum': 1}]}, 0.5, 2), ({'anyOf': either}, 'a', None),
                ({'oneOf': [{'minimum': 0}, {'maximum': 1}]}, 5, 0.5),   # 0.5 fits both
                ({'oneOf': either + [{'type': 'number'}], 'discriminator': {'propertyName': 'k'}}, 2, None)):
            self.assertEqual(list(vg.check_schema(good, schema)), [], (schema, good))
            self.assertNotEqual(list(vg.check_schema(bad, schema)), [], (schema, bad))

    def test_workflow_rows_unit(self):
        """workflow.jsonl beyond one row: JSON, seq order, user.direction rows and the links to them, an empty reason
        (a warning), no rows."""
        lines = [workflow_row(1), 'not json', workflow_row(3, seq=1),
                 workflow_row(4, op='user.direction', actor='user', reason_source='user_direction', params={'via': 'x'}),
                 workflow_row(5, direction='kr-00009'), workflow_row(6, reason=' ')]
        rep = vg.Report()
        self.assertEqual(vg.check_workflow(rep, 'w', lines), {'kr-00004'})
        errs = ' | '.join(errors(rep))
        for what in ('line 2: not JSON', 'line 3: seq 1 not after 1', 'line 4: user.direction row needs actor user',
                     'line 5: direction kr-00009 is not an earlier user.direction row'):
            self.assertIn(what, errs)
        self.assertIn(('warning', 'w', '1 row(s) with an empty reason'), rep.items)
        rep = vg.Report()
        vg.check_workflow(rep, 'w', [])
        self.assertEqual(errors(rep), ['no rows'])

    def test_git_log_unit(self):
        """git.log's form: its first line, commit lines, the fields in order, dev_NN authors, ISO dates, each commit
        once, its last commit returned."""
        a, b = 'a' * 40, 'b' * 40

        def entry(sha, author='dev_1', date='2026-11-01T10:00:00+01:00'):
            return [f'commit {sha}', 'Parents: ', f'Author: {author}', f'AuthorDate: {date}', 'Committer: dev_1',
                    'CommitDate: 2026-11-01T10:00:00Z', '', '    A message', '']
        rep = vg.Report()
        self.assertEqual(vg.check_git_log(rep, 'g', io.StringIO('\n'.join(['GIT-LOG 1', '# a header'] + entry(a)))), a)
        self.assertEqual(errors(rep), [])
        bad = ['GIT-LOG 2', 'commit xyz'] + entry(b, 'Jane Doe', 'yesterday') + [f'commit {a}', 'Parents: ', 'Commit: x']
        rep = vg.Report()
        vg.check_git_log(rep, 'g', io.StringIO('\n'.join(bad + entry(b))))
        errs = ' | '.join(errors(rep))
        for what in ('first line must be "GIT-LOG 1"', "bad commit line 'commit xyz'", 'Author "Jane Doe" is not anonymised',
                     'AuthorDate "yesterday" is not ISO 8601', 'expected "Author:" after commit aaaaaaaa',
                     'a commit appears twice'):
            self.assertIn(what, errs)
        rep = vg.Report()
        vg.check_git_log(rep, 'g', io.StringIO('GIT-LOG 1\n'))
        self.assertEqual(errors(rep), ['no commits'])

    def test_dataset_rules_unit(self):
        """A repo Dataset/ folder's cross-file rules, and a zip's one top folder (no git needed)."""
        tmp = tempfile.mkdtemp(prefix='ggfd')
        self.addCleanup(shutil.rmtree, tmp, onerror=onerror)
        ds = os.path.join(tmp, 'Dataset')
        # a line separator inside a string, raw as JSON allows it: one row, as the repo's check reads it
        write(ds, 'workflow.jsonl', workflow_row(1, reason='Create the project').replace('\\u2028', ' ') + '\n')
        write(ds, 'Brief/brief.md', '# Brief\n')
        write(ds, 'History/x.txt', 'x')
        write(ds, 'Tasks/README.md', 'x')
        scenario = {'file': f'Gameplay/{SLUG}_S1.mp4', 'scenario': 1, 'name': 'Rush', 'result': 'win', 'seconds': 30}

        def check(**over):
            m = {'layout': 'godot-dataset-layout/v1', 'game': SLUG, 'title': 'Kiln Run', 'version': '1.0',
                 'commit': 'a' * 40, 'status': 'pending', 'variant': 'repo-dataset', 'pending': ['Gameplay'],
                 'scenarios': [scenario], 'totals': {'files': 5, 'bytes': 0},
                 'files': [{'path': 'workflow.jsonl', 'bytes': 1, 'sha256': '0' * 64},
                           {'path': 'Gone.txt', 'bytes': 1, 'sha256': '0' * 64}],
                 'replay_verification': None, 'build': {'config': 'Release', 'commit': 'a' * 40, 'exe': 'Build/K.exe'},
                 'history': None, 'brief': {'brief': 'Brief/brief.md', 'design': 'Brief/design.md'}, 'tasks': None}
            write(ds, 'manifest.json', json.dumps(dict(m, **over)))
            rep = vg.Report()
            vg.check_dataset(rep, ds, 'dataset')
            return rep, ' | '.join(errors(rep))
        rep, errs = check()
        for what in ('files[] lists Gone.txt, not in the dataset', 'workflow.jsonl: ', 'totals do not match files[]',
                     f'scenario file Gameplay/{SLUG}_S1.mp4 not in files[]', 'variant repo-dataset has build null',
                     'replay_verification is null but ReplayScripts/ is not listed as pending', 'no git.log',
                     'no Brief/design.md', 'Brief/brief.md is nearly empty', 'a repo Dataset/ has no History/',
                     'a repo Dataset/ has no Tasks/'):
            self.assertIn(what, errs)
        self.assertNotIn('not JSON', errs)
        warns = ' | '.join(m for s, a, m in rep.items if s == 'warning')
        self.assertIn('status pending: Gameplay', warns)
        self.assertIn('no user.direction rows', warns)
        rep, errs = check(status='complete', pending=['ReplayScripts'], scenarios=[])
        for what in ('status complete but no ReplayScripts/Verification/report.json', 'status complete with pending entries',
                     'status complete needs replay_verification with pass true or false', 'no scenario videos'):
            self.assertIn(what, errs)
        for cut in ('ReplayScripts/Verification/report.json', 'GodotProject/assets.manifest.json'):
            write(ds, cut, '{"schema": ')   # cut short: an error, never a traceback
        rep, errs = check(variant='full')
        self.assertEqual([a for s, a, m in rep.items if m.startswith('not JSON: ')],
                         ['dataset: report.json', 'dataset: GodotProject/assets.manifest.json'])
        rep, errs = check(platform={'kind': 'tablet'})
        self.assertIn("$.platform.kind: \"tablet\" not one of ['desktop', 'mobile']", errs)
        write(ds, 'manifest.json', 'not json')
        rep = vg.Report()
        vg.check_dataset(rep, ds, 'dataset')
        self.assertTrue(errors(rep)[0].startswith('manifest.json is not JSON'), rep.items)
        z = os.path.join(tmp, 'two.zip')
        with zipfile.ZipFile(z, 'w') as zf:
            zf.writestr('a/manifest.json', '{}')
            zf.writestr('b/x.txt', 'x')
        rep = vg.Report()
        vg.check_dataset(rep, z, 'dataset')
        self.assertEqual(errors(rep), ['the zip must hold exactly one top folder (<game>/)'])

    def test_split_tasks(self):
        """split-tasks.py: the agent's half (everything but milestones, the seed without its reference: play_scene,
        play_args and player included) and the grader's half (milestones, seed.reference), which merge back into the
        task; exit 2 for a file that isn't JSON or whose name isn't its file's."""
        if not os.path.isfile(os.path.join(TOOLS, 'split-tasks.py')):
            self.skipTest('no split-tasks.py')
        tmp = tempfile.mkdtemp(prefix='ggfs')
        self.addCleanup(shutil.rmtree, tmp, onerror=onerror)
        t = task('a' * 40, 'b' * 40)
        write(tmp, f'in/{t["name"]}.json', json.dumps(t))
        write(tmp, 'in/broken.json', '{')
        write(tmp, 'in/other.json', json.dumps(dict(t, name='renamed')))
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'split-tasks.py'), os.path.join(tmp, 'in'),
                            os.path.join(tmp, 'out')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(json.loads(r.stdout), [{'name': t['name'], 'title': t['title'], 'kind': 'bug_fix',
                                                 'difficulty': 'hard'}])
        agent = json.loads(read(os.path.join(tmp, 'out', t['name'], 'task.json')))
        grader = json.loads(read(os.path.join(tmp, 'out', t['name'], 'grader.json')))
        self.assertEqual(sorted(agent), sorted(k for k in t if k != 'milestones'))
        self.assertNotIn('reference', agent['seed'])
        self.assertEqual(grader, {'name': t['name'], 'seed': {'reference': 'b' * 40}, 'milestones': t['milestones']})
        self.assertEqual(dict(agent, milestones=grader['milestones'], seed=dict(agent['seed'], **grader['seed'])), t)

    def test_files_closed(self):
        """Every file the validator reads is closed once read (an open one is a ResourceWarning, which the task try's
        tests make an error): the format files it loads at import, and a repo's assets.manifest.json."""
        tmp = tempfile.mkdtemp(prefix='ggfr')
        self.addCleanup(shutil.rmtree, tmp, onerror=onerror)
        git(tmp, 'init', '-q')
        write(tmp, 'assets.manifest.json', json.dumps({'schema': 'assets-manifest/v1', 'project': 'KilnRun', 'assets': []}))
        write(tmp, 'project.godot', 'config_version=5\n')
        write(tmp, 'Platform.json', '{"platform":"mobile","orientation":"portrait"}\n')
        git(tmp, 'add', 'assets.manifest.json', 'project.godot', 'Platform.json')
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always', ResourceWarning)
            again = load('validate_game_again', 'validate-game.py')
            again.check_repo(again.Report(), tmp)
        self.assertEqual([str(w.message) for w in seen if issubclass(w.category, ResourceWarning)], [])

    def test_cli_any_name(self):
        """The findings print whatever the console's code page: a name it lacks (Ω, not in cp1252) is printed, and the
        verdict is the exit code, never a traceback."""
        tmp = tempfile.mkdtemp(prefix='ggfc')
        self.addCleanup(shutil.rmtree, tmp, onerror=onerror)
        repo = os.path.join(tmp, SLUG)
        os.makedirs(repo)
        git(repo, 'init', '-q', '-b', 'main')
        for k, v in (('core.hooksPath', os.path.join(tmp, 'nohooks')), ('commit.gpgsign', 'false')):
            git(repo, 'config', k, v)
        write(repo, 'game/Ω.gd', 'extends Node\n')
        commit(repo, 'A script without its .uid')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'validate-game.py'), repo, '--quiet'], capture_output=True,
                           env=dict(os.environ, PYTHONIOENCODING='cp1252'))
        self.assertEqual(r.returncode, 2, r.stderr.decode('utf-8', 'replace'))
        self.assertIn('game/Ω.gd: no .uid tracked', r.stdout.decode('utf-8'))

    def test_wildcard_takes_one(self):
        """A select that takes one object by a wildcard name alone is a warning, never an error (a teleport to Coin*
        goes to CoinSpawner); one narrowed by its component, tag or full name is not."""
        def report(teleport, point, first):
            t = task('a' * 40, 'b' * 40)
            checks = t['milestones'][2]['checks']
            checks[0]['measure'] = {'probe': 'player', 'field': 'dist', 'to': {'object': point}, 'agg': 'min'}
            checks[1]['play']['inputs'].append({'t': 9, 'teleport_to': teleport, 'distance': 0.3, 'hold': 0.5})
            checks[2]['measure'] = {'probe': 'objects', 'select': first, 'field': 'speed', 'of': 'first'}
            rep = vg.Report()
            vg.check_task(rep, 'repo: Tasks', 'x', t, SLUG, None)
            self.assertEqual(errors(rep), [])
            return [m for s, a, m in rep.items if s == 'warning']
        ws = report({'name': 'Coin*'}, {'name': 'Lamp*'}, {'name': 'Coin?'})
        self.assertEqual(len(ws), 3, ws)
        staged = [{'t': 3, 'pin': {'name': 'Foe*'}, 'hold': 1}, {'t': 4, 'damage': 5, 'to': {'name': 'Foe*'}},
                  {'t': 5, 'set': 'health', 'on': {'name': 'Foe*'}, 'value': 1},
                  {'t': 6, 'set': 'health', 'on': {'name': 'Crate*'}, 'value': 1, 'all': True}]
        t = task('a' * 40, 'b' * 40)
        t['milestones'][2]['checks'][1]['play']['inputs'].extend(staged)
        self.assertEqual(vg.task_semantic_errors(t), [])
        said = ' | '.join(vg.task_warnings(t))
        for what in ('pin {"name": "Foe*"} holds the nearest', 'damage to {"name": "Foe*"} strikes the nearest',
                     'set on {"name": "Foe*"} is written on the nearest'):
            self.assertIn('play collect: ' + what + ' object whose name fits', said)
        self.assertNotIn('Crate*', said)   # every match is written: none is picked
        for start in ('x: play collect: teleport_to {"name": "Coin*"} goes to the nearest object whose name fits',
                      'x: check hero_on_ground: the point {"object": {"name": "Lamp*"}} stands at the first',
                      'x: check enemies_move: the select {"name": "Coin?"} reads the first'):
            self.assertTrue(any(w.startswith(start) for w in ws), (start, ws))
        self.assertEqual(report({'name': 'Coin*', 'component': 'Coin'}, {'name': 'Lamp_1'},
                                {'name': 'Coin*', 'tag': 'Coin'}), [])
        for key, value in (('effect', True), ('owner', {'tag': 'Yard'}), ('mesh', 'Rock_LOD0'), ('text', '^SCORE'),
                           ('where', [{'prop': 'lit', 'op': '==', 'value': True}])):
            self.assertFalse(vg.wild({'name': 'Smoke*', key: value}), key)   # a select's own narrowing keys
        t = task('a' * 40, 'b' * 40)
        t['milestones'][2]['checks'][2]['measure'] = {'probe': 'components', 'select': {'name': 'Smoke*', 'effect': True},
                                                      'field': 'active', 'of': 'first'}
        self.assertEqual(vg.task_warnings(t), [])

    def test_schema_first(self):
        """A task the schema refuses gets the schema's errors, never a traceback from the rules that read its values."""
        t = task('a' * 40, 'b' * 40)
        t['milestones'][2]['checks'][0]['weight'] = '3'
        t['milestones'][2]['checks'][1]['measure']['select']['rect'] = ['a', 0, 1, 1]
        t['milestones'][3]['checks'][0]['name'] = ['hero_moves']
        rep = vg.Report()
        self.assertFalse(vg.check_task(rep, 'repo: Tasks', 'x', t, SLUG, None))
        self.assertTrue(errors(rep), rep.items)
        rep = vg.Report()
        self.assertTrue(vg.check_task(rep, 'repo: Tasks', 'x', task('a' * 40, 'b' * 40), SLUG, None))
        self.assertEqual(errors(rep), [])

    def test_a_union_with_a_tag_reports_the_shape_its_tag_names(self):
        """A check is told apart by its kind and a measure by its probe: a missing or unknown tag says so and lists
        the ones there are, and anything else is the named shape's own problem, at its own path."""
        def problems(change):
            t = task('a' * 40, 'b' * 40)
            change(t['milestones'][2]['checks'][1])
            return list(vg.check_schema(t, vg.SCHEMAS['game-task']))
        at = '$.milestones[2].checks[1]'
        self.assertEqual(problems(lambda c: c.pop('kind')), [f'{at}: missing "kind"'])
        (wrong,) = problems(lambda c: c.update(kind='probes'))
        self.assertTrue(wrong.startswith(f'{at}.kind: "probes" not one of [') and "'build'" in wrong
                        and "'probe'" in wrong, wrong)
        self.assertEqual(problems(lambda c: c['measure'].pop('probe')), [f'{at}.measure: missing "probe"'])
        (refused,) = problems(lambda c: c['measure'].update(probe='actors'))
        self.assertTrue(refused.startswith(f'{at}.measure.probe: "actors" not one of [') and "'objects'" in refused,
                        refused)
        self.assertEqual(problems(lambda c: c['measure'].update(sample=1)),
                         [f'{at}.measure: unexpected key "sample"'], "the measure's own shape, never 'matches none'")
        self.assertEqual(problems(lambda c: None), [])


# ---- the task schema as the validator's rules need it ------------------------------------------------------------------
def probe_check(measure, play='look', expect=None):
    return {'name': 'p', 'kind': 'probe', 'describe': 'x', 'play': play, 'measure': measure,
            'expect': expect or {'op': '>=', 'calibrate': 0.5}}


class Schema(unittest.TestCase):
    S = vg.SCHEMAS['game-task']
    KINDS = ('player', 'camera', 'objects', 'components', 'pieces', 'widgets', 'ui', 'screen', 'frames', 'spawns', 'log', 'audio',
             'ground', 'drawn', 'render', 'world',
             'frame', 'sight', 'clearance', 'overlap', 'spacing', 'coverage', 'silhouette')   # the probe kinds that read a field (and `seen`, below)
    MEASURE = {kind: ref.split('/')[-1]
               for kind, ref in S['$defs']['Probe']['properties']['measure']['discriminator']['mapping'].items()}
    SHAPE = {kind: ref.split('/')[-1]   # the check kinds' definitions
             for kind, ref in S['$defs']['Milestone']['properties']['checks']['items']['discriminator']['mapping'].items()}
    RUBRIC = [{'key': 'k', 'criterion': 'x'}]
    # a valid check of each kind, given its name and kind where it is used
    CHECKS = {'build': {}, 'boot': {'seconds': 60}, 'package': {}, 'log_absent': {'pattern': 'Error'},
              'source_absent': {'pattern': 'TaskProbe'},
              'file_exists': {'glob': '*.gd'}, 'judge': {'question': 'q', 'rubric': RUBRIC},
              'code_judge': {'question': 'q', 'rubric': RUBRIC},
              'probe': probe_check({'probe': 'log', 'pattern': 'Error'})}
    # every character a play argument (one at its 60) and a scene's path may hold
    ARGS = ['-Level=Yard_2', '--seed:7,8', '-config/night.cfg', 'X', 'x' * 60]
    SCENE = 'res://scenes/Town_2-b.Night (1).tscn'

    def ok(self, value, ref):
        return list(vg.check_schema(value, self.S['$defs'][ref], self.S))

    def test_kinds(self):
        """The probe kinds and the check kinds are the ones the validator's rules are written for; a kind the format
        has not is refused by name."""
        self.assertEqual(sorted(self.MEASURE), sorted(self.KINDS + ('seen', 'track', 'agree', 'contact')))   # seen: class Seen
        self.assertEqual(sorted(self.SHAPE), sorted(self.CHECKS))
        extra = {'objects': {'select': {'component': 'Enemy'}}, 'components': {'select': {'component': 'Light3D'}},
                 'widgets': {'select': {'component': 'Slider'}}, 'spawns': {'component': 'Projectile'},
                 'log': {'pattern': 'Error'}, 'drawn': {'near': {'point': {'xyz': [0, 0, 0]}, 'radius': 1}},
                 'ground': {'xz': [0, 0]}, 'pieces': {'select': {'mesh': 'Rock*'}}}
        fields = {'player': 'y', 'camera': 'yaw', 'objects': 'count', 'components': 'count', 'widgets': 'count',
                  'ui': 'count', 'screen': 'luminance', 'spawns': 'spawned', 'log': 'count', 'audio': 'count',
                  'drawn': 'drawn', 'render': 'draw_calls', 'world': 'time_scale', 'ground': 'height', 'pieces': 'count'}
        fields.update({'frame': 'on_screen', 'sight': 'clear', 'clearance': 'distance', 'overlap': 'pairs',
                       'spacing': 'nn_spread', 'coverage': 'min', 'silhouette': 'inside', 'frames': 'changed_max'})
        extra.update({kind: {'select': {'tag': 'piece'}} for kind in
                      ('frame', 'overlap', 'spacing', 'silhouette')})
        extra.update({'sight': {'from': {'xyz': [0, 0, 0]}, 'to': {'tag': 'piece'}},
                      'clearance': {'select': {'tag': 'piece'}, 'to': {'tag': 'road'}},
                      'coverage': {'box': [0, 0, 10, 10], 'height': 1},
                      'frames': {'rect': [0, 0, 1, 1], 'from': 0}})
        for probe in self.KINDS:
            measure = dict({'probe': probe, 'field': fields[probe]}, **extra.get(probe, {}))
            self.assertEqual(self.ok(probe_check(measure, 'look', {'op': '>=', 'value': 1}), 'Probe'), [], probe)
        for refused in ('light', 'grading', 'asset', 'trace', 'actors'):
            self.assertNotEqual(self.ok(probe_check({'probe': refused, 'field': 'count'}), 'Probe'), [], refused)
        for play in ('editor', 'trace'):
            self.assertNotEqual(self.ok(probe_check({'probe': 'player', 'field': 'y'}, play), 'Probe'), [], play)
        for field in ('draw_calls', 'triangles', 'texture_mb'):   # a budget: a number of its own, a literal value
            c = probe_check({'probe': 'render', 'field': field, 'agg': 'max'}, 'look', {'op': '<=', 'value': 700})
            self.assertEqual(self.ok(c, 'Probe'), [], field)
            self.assertEqual(vg.probe_errors(c, {'commit': 'a'}, 'b', {}), [], field)

    def test_touch_inputs(self):
        play = {'name': 'thumbs', 'seconds': 30, 'inputs': [
            {'t': 1, 'tap': [0.5, 0.5]}, {'t': 2, 'tap': {'widget': 'Jump*'}, 'hold': 0.5, 'finger': 1},
            {'t': 3, 'drag': [[0.2, 0.8], {'widget': 'Stick'}, [0.4, 0.6]], 'over': 0.5, 'hold': 2, 'finger': 0},
            {'t': 9, 'key': '<Keyboard>/escape', 'press': True}]}
        self.assertEqual(self.ok(play, 'TaskPlay'), [])
        # a widget is a name, a class or a caption as shown: any text but control characters ("On/Off", "开始游戏")
        for shown in ('Hud/Jump', 'On/Off', '开始游戏', 'Ready?  Go!'):
            self.assertEqual(self.ok(dict(play, inputs=[{'t': 1, 'tap': {'widget': shown}}]), 'TaskPlay'), [], shown)
        for bad in ({'t': 1, 'tap': [1.5, 0.5]}, {'t': 1, 'tap': [0.5]}, {'t': 1, 'tap': [0.5, 0.5], 'finger': 10},
                    {'t': 1, 'drag': [[0.5, 0.5]]}, {'t': 1, 'tap': {'widget': 'Hud\nJump'}},
                    {'t': 1, 'tap': {'widget': ''}},
                    {'t': 1, 'tap': [0.5, 0.5], 'hold': 0}, {'t': 9, 'key': 'Android_Back', 'press': True}):
            self.assertNotEqual(self.ok(dict(play, inputs=[bad]), 'TaskPlay'), [], bad)

    def test_lit_and_glow(self):
        lamp = {'tag': 'lamp', 'has': {'lit': True}}
        for probe, select in (('objects', lamp), ('components', {'component': 'Light3D', 'owner': lamp})):
            lit = probe_check({'probe': probe, 'select': select, 'field': 'lit', 'of': 'first'}, 'look',
                              {'op': '>=', 'value': 1})
            self.assertEqual(self.ok(lit, 'Probe'), [], probe)
            self.assertEqual(vg.probe_errors(lit, {'commit': 'a'}, 'b', {}), [], 'whether it is lit is a fact')
            glow = probe_check({'probe': probe, 'select': select, 'field': 'glow', 'of': 'first'})
            self.assertEqual(self.ok(glow, 'Probe'), [], probe)
            self.assertEqual(vg.probe_errors(glow, {'commit': 'a'}, 'b', {}), [])
            literal = dict(glow, expect={'op': '>=', 'value': 2})
            self.assertEqual(vg.probe_errors(literal, {'commit': 'a'}, 'b', {}),
                             [f"check p: a {probe} measure's glow depends on what a build chose, so its threshold is "
                              'calibrated or relative to the start, never a literal value'])
        self.assertNotEqual(self.ok({'lit': False}, 'Has'), [])   # only true: a part that is lit

    def test_a_render_measure_shares_its_play_with_no_reading_that_draws(self):
        """A lit or glow reading, or a select with has.lit, may make the probe draw a part alone: those draw calls
        are in the frame's totals, so a budget is read in a play with none of them."""
        budget = dict(probe_check({'probe': 'render', 'field': 'draw_calls', 'agg': 'max'}, 'look',
                                  {'op': '<=', 'value': 700}), name='budget')
        lamp = {'tag': 'lamp'}
        tour = {'name': 'tour', 'seconds': 10, 'inputs': [{'t': 1, 'teleport_to': {'has': {'lit': True}}}]}
        for reading, play in (
                ({'probe': 'objects', 'select': lamp, 'field': 'lit', 'of': 'first'}, 'look'),
                ({'probe': 'components', 'select': {'component': 'Light3D'}, 'field': 'glow', 'of': 'max'}, 'look'),
                ({'probe': 'objects', 'select': {'has': {'lit': True}}, 'field': 'count'}, 'look'),
                ({'probe': 'drawn', 'near': {'point': {'xyz': [0, 0, 0]}, 'radius': 1}, 'field': 'drawn'}, 'look'),
                ({'probe': 'player', 'field': 'y'}, tour)):
            checks = [dict(budget, play=play), dict(probe_check(reading, play, {'op': '>=', 'calibrate': 0.5}), name='lamp')]
            name = play if isinstance(play, str) else play['name']
            by = 'lamp' if isinstance(play, str) else 'budget'   # the tour's own inputs select by has.lit
            self.assertEqual(vg.render_errors(checks), [
                f'play {name} takes a render measure and also makes the probe render (check {by}: a drawn, lit or '
                'glow reading, or a select with has.lit): give the render measure a play with none of them'], reading)
        apart = [budget, dict(probe_check({'probe': 'objects', 'select': lamp, 'field': 'lit'}, 'drive'), name='lamp')]
        self.assertEqual(vg.render_errors(apart), [])
        plain = [budget, dict(probe_check({'probe': 'objects', 'select': lamp, 'field': 'count'}, 'look'), name='lamp')]
        self.assertEqual(vg.render_errors(plain), [])
        self.assertEqual(vg.render_errors([budget], {'tag': 'hero', 'has': {'lit': True}}), [
            'the task takes a render measure and its player select has has.lit, which makes the probe render in every '
            'play: name the player another way'])
        self.assertEqual(vg.render_errors([budget], {'tag': 'hero'}), [])
        t = task('a' * 40, 'b' * 40)
        t['milestones'][2]['checks'] += [budget, dict(probe_check({'probe': 'objects', 'select': lamp, 'field': 'lit'},
                                                                  'look', {'op': '>=', 'value': 1}), name='lamp_lit')]
        self.assertTrue(any('takes a render measure and also makes the probe render' in e
                            for e in vg.task_semantic_errors(t)))

    def test_sounds_that_start(self):
        near = {'near': {'point': {'object': {'tag': 'door'}}, 'radius': 3}, 'sound_class': 'SFX'}
        for field in ('started', 'started_audible', 'sounds', 'repeats'):   # how many started: a literal value
            c = probe_check({'probe': 'audio', 'select': near, 'field': field, 'window': [2, 3]}, 'look',
                            {'op': '>=', 'value': 1})
            self.assertEqual(self.ok(c, 'Probe'), [], field)
            self.assertEqual(vg.probe_errors(c, {'commit': 'a'}, 'b', {}), [], field)
        self.assertNotEqual(self.ok(probe_check({'probe': 'audio', 'field': 'takes'}), 'Probe'), [])
        for field in ('sounds', 'repeats'):   # one reading of the whole window: nothing to aggregate
            c = probe_check({'probe': 'audio', 'field': field, 'agg': 'sum'}, 'look', {'op': '>=', 'value': 1})
            self.assertEqual(vg.probe_errors(c, {'commit': 'a'}, 'b', {}),
                             [f"check p: an audio measure's {field} is read from the names of the sounds that started in "
                              'its window: it takes no `agg`'])
        banded = dict(near, near={'point': {'xyz': [0, 0, 0]}, 'radius': 3, 'y_min': 2, 'y_max': 1})
        c = probe_check({'probe': 'audio', 'select': banded, 'field': 'started'}, 'look', {'op': '>=', 'value': 1})
        self.assertEqual(vg.probe_errors(c, {'commit': 'a'}, 'b', {}), ['check p: a near band has y_min < y_max'])

    def test_contact_stages(self):
        live = {'tag': 'foe', 'where': [{'prop': 'dead', 'op': '==', 'value': False}]}
        play = {'name': 'duel', 'seconds': 12, 'inputs': [
            {'t': 1, 'set': 'health', 'on': {'tag': 'foe'}, 'value': 1, 'all': True},
            {'t': 1, 'set': 'Health.current', 'on': {'player': True}, 'value': 500},
            {'t': 2, 'pin': live, 'hold': 3, 'front': 1.5},
            {'t': 2, 'pin': {'player': False, 'component': 'CollisionObject3D', 'has': {'visible': True},
                             'near': {'point': {'player': True}, 'radius': 6}}, 'hold': 1,
             'at': {'object': {'component': 'Flare'}}, 'offset': [0, 0.5, 0]},
            {'t': 2.3, 'key': '<Keyboard>/j', 'press': True},
            {'t': 3, 'damage': 20, 'to': {'player': True}},
            {'t': 4, 'damage': 5, 'to': live, 'from': {'name': 'Turret'}}]}
        self.assertEqual(self.ok(play, 'TaskPlay'), [])
        for bad in ({'t': 1, 'pin': live}, {'t': 1, 'pin': live, 'hold': 0}, {'t': 1, 'pin': live, 'hold': 1, 'front': -1},
                    {'t': 1, 'damage': 0, 'to': live}, {'t': 1, 'damage': 5}, {'t': 1, 'set': 'items[0]', 'on': live, 'value': 1},
                    {'t': 1, 'set': 'health', 'on': live}, {'t': 1, 'set': 'health', 'on': live, 'value': [1]}):
            self.assertNotEqual(self.ok(dict(play, inputs=[bad]), 'TaskPlay'), [], bad)
        for field in ('frozen', 'damage_taken'):
            c = probe_check({'probe': 'objects', 'select': live, 'field': field, 'of': 'max', 'agg': 'max'}, play,
                            {'op': '>=', 'value': 0.05})
            self.assertEqual(self.ok(c, 'Probe'), [], field)
        self.assertNotEqual(self.ok(probe_check({'probe': 'objects', 'select': live, 'field': 'focus_player'}), 'Probe'), [])
        for field in ('time_scale', 'flow', 'paused'):
            c = probe_check({'probe': 'world', 'field': field, 'window': [2, 3], 'agg': 'min'}, play, {'op': '<', 'value': 1})
            self.assertEqual(self.ok(c, 'Probe'), [], field)
            self.assertEqual(vg.probe_errors(c, {'commit': 'a'}, 'b', {}), [], field)
        self.assertNotEqual(self.ok(probe_check({'probe': 'world', 'field': 'time_dilation'}), 'Probe'), [])

        def errs(*inputs):
            c = probe_check({'probe': 'player', 'field': 'x'}, {'name': 'duel', 'seconds': 12, 'inputs': list(inputs)},
                            {'op': '>=', 'value': 1})
            self.assertEqual(self.ok(c, 'Probe'), [], inputs)
            return vg.probe_errors(c, {'commit': 'a'}, 'b', {})
        self.assertEqual(errs(*play['inputs']), [])
        self.assertEqual(errs({'t': 1, 'pin': {'player': True}, 'hold': 2}),
                         ['check p: play duel pins the player: a pin holds another object (a teleport holds the player)'])
        self.assertEqual(errs({'t': 1, 'pin': live, 'hold': 2, 'front': 1, 'at': {'player': True}}),
                         ['check p: play duel pins an object `front` of the player or `at` a point, not both'])

    def test_task_level(self):
        S = self.S
        t = task('a' * 40, 'b' * 40)
        self.assertEqual(list(vg.check_schema(t, S)), [])
        self.assertEqual(S['properties']['engine']['const'], 'godot-4.7')
        for bad in ({'engine': '4.7'}, {'engine': 'godot-4.3'}, {'play_scene': 'scenes/Main.tscn'},
                    {'play_scene': 'res://scenes/Main.txt'}, {'play_args': ['-scenario', 'two words']},
                    {'play_args': ['x'] * 17}, {'play_args': ['-' + 'x' * 61]}, {'play_args': ['x' * 61]},
                    {'player': {'class': 'Hero'}}, {'play_map': 'res://scenes/Main.tscn'}):
            self.assertNotEqual(list(vg.check_schema(dict(t, **bad), S)), [], bad)
        for good in ({'play_scene': None, 'play_args': []}, {'play_scene': 'res://scenes/Level (2).tscn'},
                     {'play_args': ['-x'] * 16}, {'play_scene': self.SCENE, 'play_args': self.ARGS},
                     {'player': {'name': 'Hero', 'component': 'HeroController'}}, {'player': None}):
            self.assertEqual(list(vg.check_schema(dict(t, **good), S)), [], good)
        self.assertEqual(vg.task_semantic_errors(t), [])

    def test_check_names_its_kind(self):
        """A check without `kind` passed (build, boot and package take a name alone, and the checks' discriminator hides a
        second match) and the checker then had no kind to run it by: every check names its kind, with no default."""
        for kind, rest in self.CHECKS.items():
            check = dict(rest, name='c', kind=kind)
            self.assertEqual(self.ok({'name': 'm', 'checks': [check]}, 'Milestone'), [], kind)
            del check['kind']
            self.assertNotEqual(self.ok({'name': 'm', 'checks': [check]}, 'Milestone'), [], kind)
            self.assertNotIn('default', self.S['$defs'][self.SHAPE[kind]]['properties']['kind'], kind)


# ---- a game's platform --------------------------------------------------------------------------------------------------
def mobile_files(orientation):
    """(project.godot, export_presets.cfg) of a mobile game as templates/new-game.ps1 -Platform mobile fills them in."""
    size = vg.PHONE_SIZE[orientation]
    project = template('project.godot', MOBILE_TEMPLATE)
    for mark, value in (('__PHONE_WIDTH__', size[0]), ('__PHONE_HEIGHT__', size[1]),
                        ('__HANDHELD__', vg.ORIENTATIONS.index(orientation))):
        project = project.replace(mark, str(value))
    return project, template('export_presets.cfg', MOBILE_TEMPLATE)


class Platform(unittest.TestCase):
    """read_platform, the one reader of Platform.json, and its command line face."""

    def folder(self, text=None):
        d = tempfile.mkdtemp(prefix='ggfm')
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        if text is not None:
            write(d, 'Platform.json', text)
        return d

    def test_the_reader(self):
        self.assertIsNone(vg.read_platform(self.folder()))
        self.assertEqual(vg.platform_of(self.folder()), {'platform': 'desktop'})
        d = self.folder(json.dumps({'platform': 'mobile', 'orientation': 'portrait'}))
        self.assertEqual(vg.read_platform(d), 'portrait')
        self.assertEqual(vg.platform_of(d), {'platform': 'mobile', 'orientation': 'portrait', 'width': 1080, 'height': 1920})
        self.assertEqual(vg.platform_of(self.folder('\ufeff{"platform": "mobile", "orientation": "landscape"}')),
                         {'platform': 'mobile', 'orientation': 'landscape', 'width': 1920, 'height': 1080})
        for bad in ('{"platform": "desktop"}', '{"platform": "mobile"}', 'not json', '["mobile", "portrait"]', '',
                    '{"platform": "mobile", "orientation": "sideways"}',
                    '{"platform": "mobile", "orientation": "portrait", "tablet": true}'):
            with self.assertRaises(ValueError, msg=bad):
                vg.read_platform(self.folder(bad))
            with self.assertRaises(ValueError, msg=bad):
                vg.platform_said(bad)

    def test_the_reader_from_the_command_line(self):
        tool = os.path.join(TOOLS, 'validate-game.py')
        r = subprocess.run([sys.executable, tool, '--platform', self.folder()], capture_output=True, text=True)
        self.assertEqual((r.returncode, json.loads(r.stdout)), (0, {'platform': 'desktop'}))
        r = subprocess.run([sys.executable, tool, '--platform', self.folder('{"platform":"mobile","orientation":"landscape"}\n')],
                           capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout), {'platform': 'mobile', 'orientation': 'landscape', 'width': 1920, 'height': 1080})
        self.assertEqual(len(r.stdout.splitlines()), 1)
        r = subprocess.run([sys.executable, tool, '--platform', self.folder('{"platform": "mobile"}')], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (2, ''))
        self.assertIn('Platform.json must be', r.stderr)

    def test_the_cli_needs_nothing_but_the_folder(self):
        """--platform answers from a copy of the script alone: no format file, no schema, no git."""
        d = self.folder('{"platform":"mobile","orientation":"landscape"}\n')
        alone = os.path.join(d, 'validate-game.py')
        shutil.copy(os.path.join(TOOLS, 'validate-game.py'), alone)
        r = subprocess.run([sys.executable, alone, '--platform', d], capture_output=True, text=True)
        self.assertEqual((r.returncode, json.loads(r.stdout), r.stderr),
                         (0, {'platform': 'mobile', 'orientation': 'landscape', 'width': 1920, 'height': 1080}, ''))

    def test_the_sizes_a_game_is_played_at(self):
        size = vg.SPEC['repo']['platform']['size']
        self.assertEqual(size['desktop'], {'width': 1920, 'height': 1080})
        self.assertEqual({k: (v['width'], v['height']) for k, v in size['mobile'].items()}, vg.PHONE_SIZE)
        self.assertEqual({k: (v['width'], v['height']) for k, v in vg.load_json(
            os.path.join(REPO, 'docs', 'dataset-layout-v1.json'))['gameplay_video']['mobile'].items()}, vg.PHONE_SIZE)


class Mobile(unittest.TestCase):
    """Rule `mobile`: a mobile game's project settings and its Android preset, and a mobile dataset's manifest; a
    desktop game is not looked at."""

    def game(self, platform=None, project=None, presets=None):
        d = tempfile.mkdtemp(prefix='ggfm')
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        if platform is not None:
            write(d, 'Platform.json', platform if isinstance(platform, str) else json.dumps(platform))
        for name, text in (('project.godot', project), ('export_presets.cfg', presets)):
            if text is not None:
                write(d, name, text)
        return d

    def said(self, d, files=('Platform.json',)):
        rep = vg.Report()
        vg.check_mobile(rep, d, list(files))
        return [m.replace(self.KEEP, '') for sev, area, m in rep.items if area == 'mobile' and sev == 'error']

    KEEP = ' (godot-mobile-game skill, "Start": the project settings stay as new-game.ps1 made them)'

    def test_a_desktop_game_is_not_looked_at(self):
        self.assertEqual(self.said(self.game(project=template('project.godot'), presets=template('export_presets.cfg')),
                                   files=()), [])
        self.assertEqual(self.said(self.game(), files=()), [])

    def test_the_template_passes_for_both_orientations(self):
        for orientation in ('landscape', 'portrait'):
            project, presets = mobile_files(orientation)
            self.assertNotIn('__', project + presets)
            self.assertEqual(vg.mobile_project_errors(orientation, project), [], orientation)
            self.assertEqual(vg.mobile_preset_errors(presets), [], orientation)
            d = self.game({'platform': 'mobile', 'orientation': orientation}, project, presets)
            self.assertEqual(self.said(d), [])
            rep = vg.Report()
            vg.check_mobile(rep, d, ['Platform.json'])
            self.assertEqual([m for s, a, m in rep.items if s == 'note'],
                             [f'an Android phone game held in {orientation}: the project settings agree with Platform.json'])
        self.assertEqual(vg.godot_config(mobile_files('portrait')[1])['preset.1.options']['package/unique_name'],
                         'com.kilnrun.game')

    def test_each_project_setting_that_disagrees_is_named(self):
        project, _ = mobile_files('portrait')

        def errs(old, new, orientation='portrait'):
            self.assertIn(old, project)
            return vg.mobile_project_errors(orientation, project.replace(old, new))
        self.assertEqual(errs('x', 'x', 'landscape'),
                         ['display/window/size is 1080x1920, but Platform.json says landscape (1920x1080)',
                          'display/window/handheld/orientation=1 (portrait), but Platform.json says landscape'])
        self.assertIn('handheld/orientation=6 (sensor),', errs('handheld/orientation=1', 'handheld/orientation=6')[0])
        self.assertEqual(errs('handheld/orientation=1', 'handheld/orientation=5'), [])     # sensor portrait: held one way
        self.assertIn('orientation=0 (landscape)', errs('window/handheld/orientation=1\n', '')[0])   # the engine's default
        self.assertEqual(errs('renderer/rendering_method="mobile"', 'renderer/rendering_method="forward_plus"'),
                         ['rendering/renderer/rendering_method="forward_plus": a mobile game uses the Mobile renderer '
                          '("mobile"), never the desktop renderer'])
        self.assertIn('rendering_method="forward_plus"', errs('renderer/rendering_method="mobile"\n', '')[0])   # default
        self.assertEqual(errs('renderer/rendering_method.mobile="mobile"\n', ''), [])       # default "mobile"
        self.assertIn('rendering_method.mobile="gl_compatibility"',
                      errs('rendering_method.mobile="mobile"', 'rendering_method.mobile="gl_compatibility"')[0])
        self.assertIn('import_etc2_astc is not true', errs('import_etc2_astc=true\n', '')[0])   # default false
        self.assertIn('quit_on_go_back is not false', errs('config/quit_on_go_back=false\n', '')[0])   # default true
        self.assertIn('stretch/mode="disabled"', errs('window/stretch/mode="canvas_items"\n', '')[0])   # the default
        self.assertEqual(errs('pointing/emulate_mouse_from_touch=true\n', ''), [])            # default true
        self.assertIn('emulate_mouse_from_touch is not true',
                      errs('emulate_mouse_from_touch=true', 'emulate_mouse_from_touch=false')[0])
        self.assertIn('emulate_touch_from_mouse is not false',
                      errs('emulate_touch_from_mouse=false', 'emulate_touch_from_mouse=true')[0])
        self.assertIn('display/window/size is 1152x648', errs('window/size/viewport_width=1080\n'
                                                              'window/size/viewport_height=1920\n', '')[0])

    def test_each_preset_setting_that_disagrees_is_named(self):
        _, presets = mobile_files('portrait')

        def errs(old, new):
            self.assertIn(old, presets)
            return vg.mobile_preset_errors(presets.replace(old, new))
        self.assertEqual(errs('name="Android"', 'name="Phone"'), ['no preset named "Android"'])
        self.assertIn('use_gradle_build is not true', errs('use_gradle_build=true', 'use_gradle_build=false')[0])
        self.assertIn('use_gradle_build is not true', errs('gradle_build/use_gradle_build=true\n', '')[0])   # default false
        self.assertIn('architectures/arm64-v8a is not true', errs('arm64-v8a=true', 'arm64-v8a=false')[0])
        self.assertEqual(errs('architectures/arm64-v8a=true\n', ''), [])                     # default true
        self.assertEqual(errs('architectures/x86_64=false', 'architectures/x86_64=true'),
                         ['architectures/x86_64 is true: a mobile game is built for arm64 alone'])
        self.assertEqual(errs('gradle_build/min_sdk="26"', 'gradle_build/min_sdk="24"'), ['gradle_build/min_sdk=24: at least 26'])
        self.assertEqual(errs('gradle_build/target_sdk="34"', 'gradle_build/target_sdk="33"'),
                         ['gradle_build/target_sdk=33: at least 34'])
        self.assertEqual(errs('gradle_build/min_sdk="26"', 'gradle_build/min_sdk=""'), [])   # the engine's own: 29
        self.assertEqual(errs('gradle_build/target_sdk="34"\n', ''), [])                     # the engine's own: 36
        self.assertIn("the Android package name is 'com.example.$genname': com.<project in lower case>.game",
                      errs('package/unique_name="com.kilnrun.game"\n', '')[0])               # the engine's default
        self.assertIn("package name is 'org.kiln.run'", errs('"com.kilnrun.game"', '"org.kiln.run"')[0])
        self.assertIn("package name is 'com.kiln_run.game'", errs('"com.kilnrun.game"', '"com.kiln_run.game"')[0])
        self.assertIn("for the platform 'iOS'", errs('platform="Android"', 'platform="iOS"')[0])

    def test_a_platform_file_that_says_neither_is_an_error_never_desktop(self):
        project, presets = mobile_files('portrait')
        for bad in ('{"platform": "desktop"}', '{"platform": "mobile"}', 'not json',
                    '{"platform": "mobile", "orientation": "sideways"}'):
            self.assertEqual(len(self.said(self.game(bad, project, presets))), 1, bad)

    def test_an_uncommitted_platform_file_and_missing_settings_are_named(self):
        project, presets = mobile_files('portrait')
        mobile = {'platform': 'mobile', 'orientation': 'portrait'}
        self.assertIn('not committed', self.said(self.game(mobile, project, presets), files=())[0])
        self.assertEqual(self.said(self.game(mobile)),
                         ['no project.godot (templates/new-game.ps1 -Platform mobile writes it)',
                          'no export_presets.cfg (templates/new-game.ps1 -Platform mobile writes it)'])
        self.assertEqual(self.said(self.game(mobile, project, template('export_presets.cfg'))),
                         ['export_presets.cfg: no preset named "Android"'])

    def test_the_rule_is_one_of_the_games_rules(self):
        project, presets = mobile_files('landscape')
        d = self.game({'platform': 'mobile', 'orientation': 'portrait'}, project, presets)
        rep = vg.Report()
        vg.check_rules(rep, d, ['Platform.json'])
        self.assertTrue(errors(rep, 'mobile'))

    # ---- the mobile template -------------------------------------------------------------------------------------------
    def test_the_overlay_uses_only_the_placeholders_new_game_fills(self):
        new_game = read(os.path.join(REPO, 'templates', 'new-game.ps1'))
        used = set()
        for d, _, files in os.walk(MOBILE_TEMPLATE):
            for f in files:
                used |= set(re.findall(r'__[A-Z_]+?__', read(os.path.join(d, f)) + f))
        for name in used:
            self.assertIn(f"'{name}'", new_game)
        self.assertLessEqual({'__ORIENTATION__', '__PORTRAIT__', '__PHONE_WIDTH__', '__PHONE_HEIGHT__', '__ANDROID_NAME__'}, used)
        self.assertIn("[ValidateSet('desktop', 'mobile')][string]$Platform = 'desktop'", new_game)
        self.assertIn("[ValidateSet('landscape', 'portrait')][string]$Orientation", new_game)

    # ---- a mobile dataset's manifest ---------------------------------------------------------------------------------
    class View:
        def __init__(self, platform_json=None):
            self.text = platform_json

        def open_text(self, rel):
            if self.text is None:
                raise KeyError(rel)
            return io.StringIO(self.text)

    APK = {'apk': 'KilnRun.apk', 'package': 'com.kilnrun.game', 'version_code': 1, 'version_name': '1.0', 'min_sdk': 26,
           'target_sdk': 34}

    def platform(self, manifest, platform_json=None, files=('Build/KilnRun.apk',)):
        rep = vg.Report()
        m = dict({'variant': 'full', 'build': {'config': 'Release', 'exe': 'Build/KilnRun.exe'}}, **manifest)
        vg.check_dataset_platform(rep, 'dataset', self.View(platform_json), m, set(files))
        return errors(rep), [msg for sev, _, msg in rep.items if sev == 'warning']

    def test_a_desktop_dataset_says_nothing_of_a_platform(self):
        self.assertEqual(self.platform({}), ([], []))
        self.assertEqual(self.platform({'platform': {'kind': 'desktop'}}), ([], []))
        self.assertIn('desktop game', self.platform({'build': dict(self.APK, exe='Build/KilnRun.exe')})[0][0])
        self.assertIn('says mobile, portrait', self.platform({}, '{"platform": "mobile", "orientation": "portrait"}')[0][0])

    def test_a_mobile_dataset_agrees_with_its_project_and_names_its_apk(self):
        mobile = {'platform': {'kind': 'mobile', 'orientation': 'portrait'}}
        held = '{"platform": "mobile", "orientation": "portrait"}'
        self.assertEqual(self.platform(dict(mobile, build=dict(self.APK, exe='Build/KilnRun.exe')), held), ([], []))
        found, warned = self.platform(mobile, held)
        self.assertEqual(warned, [])
        self.assertEqual(found, ['a mobile game without its APK in Build/: a mobile game is released with its Android APK; '
                                 "set up the machine's Android toolchain (machine/get-android.ps1, docs/new-machine.md "
                                 'section 3), build the release commit again (tools/godot-pipeline/build.ps1) and package '
                                 'again'])
        self.assertEqual(self.platform(dict(mobile, variant='repo-dataset', build=None), held), ([], []))   # no Build/ there
        self.assertIn('there is no GodotProject/Platform.json', self.platform(mobile)[0][0])
        self.assertIn('says mobile, landscape', self.platform(mobile, held.replace('portrait', 'landscape'))[0][0])
        self.assertIn('says its orientation', self.platform({'platform': {'kind': 'mobile'}}, held)[0][0])
        self.assertIn('GodotProject/Platform.json must be', self.platform(mobile, '{"platform": "desktop"}')[0][0])
        for change, why in (({'min_sdk': 24}, 'minSdk 24'), ({'package': 'com.Company.Product'}, 'package name'),
                            ({'apk': 'Other.apk'}, 'not in files[]')):
            build = dict(self.APK, exe='Build/KilnRun.exe', **change)
            self.assertIn(why, self.platform(dict(mobile, build=build), held)[0][0], change)
        del build['target_sdk']
        self.assertIn('without target_sdk', self.platform(dict(mobile, build=dict(build, apk='KilnRun.apk')), held)[0][0])

    def test_the_manifest_schema_takes_a_platform_and_an_apk(self):
        schema = vg.SCHEMAS['dataset-manifest']['properties']
        self.assertEqual(list(vg.check_schema({'kind': 'mobile', 'orientation': 'portrait'}, schema['platform'])), [])
        self.assertTrue(list(vg.check_schema({'kind': 'phone'}, schema['platform'])))
        build = dict(self.APK, config='Release', commit='a' * 40, exe='Build/KilnRun.exe')
        self.assertEqual(list(vg.check_schema(build, schema['build'], vg.SCHEMAS['dataset-manifest'])), [])
        self.assertTrue(list(vg.check_schema(dict(build, apk='Build/KilnRun.apk'), schema['build'], vg.SCHEMAS['dataset-manifest'])))
        self.assertNotIn('platform', vg.SCHEMAS['dataset-manifest']['required'])


# ---- the game contract and the sound rule ------------------------------------------------------------------------------
class Rules(unittest.TestCase):
    """Rules `contract` and `sound` on a game's own GDScript."""

    def said(self, files, autoload=None):
        d = tempfile.mkdtemp(prefix='ggfk')
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        for rel, text in files.items():
            write(d, rel, text)
        write(d, 'project.godot', 'config_version=5\n\n[autoload]\n\nAutoPlay="*res://addons/autoplay/autoplay.gd"\n'
              + ''.join(f'{name}="*res://{path}"\n' for name, path in (autoload or {}).items()))
        rep = vg.Report()
        vg.check_contract(rep, d, list(files) + ['project.godot'])
        vg.check_sound(rep, d, list(files) + ['project.godot'])
        return [(a, m.replace(vg.REQUIRED, '')) for s, a, m in rep.items if s == 'error'], \
               [m for s, a, m in rep.items if s == 'note']

    HURT = ('extends CharacterBody3D\n\n@export var max_health: float = 10.0\nvar health := 10.0\n\n'
            'func take_damage(amount: float, source: Node) -> float:\n\thealth -= amount\n\treturn amount\n')
    HIT = 'extends Area3D\n\nfunc _on_body_entered(body: Node) -> void:\n\tbody.take_damage(2.0, self)\n'

    def test_a_game_without_combat_is_not_held_to_the_damage_rule(self):
        errs, notes = self.said({'game/menu.gd': 'extends Control\n\nvar health_bar: ProgressBar\n'
                                                 'var healthy_label = $Label\nvar title := "Health"\n'})
        self.assertEqual(errs, [])
        self.assertEqual(notes, ['no combat (no health member, no hit function): the damage rule does not apply'])

    def test_combat_through_take_damage_passes(self):
        errs, notes = self.said({'game/enemy.gd': self.HURT, 'game/spike.gd': self.HIT})
        self.assertEqual((errs, notes), ([], []))

    def test_combat_without_the_method_or_its_call_is_named(self):
        own = 'extends Node\n\nvar hp: int = 3\n\nfunc apply_damage(n: int) -> void:\n\thp -= n\n'
        errs, _ = self.said({'game/enemy.gd': own})
        self.assertEqual(len(errs), 2, errs)
        self.assertTrue(errs[0][1].startswith('combat without a take_damage method: what can be hurt has `func '
                                              'take_damage(amount: float, source: Node) -> float`'), errs)
        self.assertIn("the game's own hit function apply_damage at game/enemy.gd:5", errs[0][1])
        self.assertTrue(errs[1][1].startswith('combat without a call of take_damage'), errs)
        untyped = self.HURT.replace('amount: float, source: Node) -> float', 'amount, source)')
        errs, _ = self.said({'game/enemy.gd': untyped, 'game/spike.gd': self.HIT})
        self.assertEqual(len(errs), 1, errs)       # the method without its types is not the contract's
        errs, _ = self.said({'game/enemy.gd': self.HURT.replace('source: Node', 'source: Node3D = null')})
        self.assertEqual([m[:36] for _, m in errs], ['combat without a call of take_damage'])

    def test_key_state_in_a_static_var_or_an_autoload_is_named(self):
        errs, _ = self.said({'game/enemy.gd': self.HURT + '\nstatic var lives: int = 3\nstatic var hit_sound_volume := 1.0\n'
                                                          'static var count := 0\n',
                             'game/spike.gd': self.HIT,
                             'game/run.gd': 'extends Node\n\nenum Phase { CALM, STORM }\nvar phase: Phase = Phase.CALM\n'
                                            'var is_dead = false\nvar best_time := 0.0\nvar state_name := "calm"\n'
                                            '\nfunc reset() -> void:\n\tvar health = 3\n'},
                            autoload={'Run': 'game/run.gd'})
        self.assertEqual(errs, [
            ('contract', 'game/enemy.gd:10: lives (combat state) is a static var: keep it on a node instance in the '
                         'scene, where a probe reads it'),
            ('contract', 'game/run.gd:4: phase (phase or state) is in the autoload Run: keep it on a node instance in '
                         'the scene, where a probe reads it'),
            ('contract', 'game/run.gd:5: is_dead (combat state) is in the autoload Run: keep it on a node instance in '
                         'the scene, where a probe reads it')])

    def test_the_factorys_own_scripts_and_comments_are_not_the_games(self):
        own = 'extends Node\nstatic var health := 1.0\nfunc deal_damage():\n\tpass\n'
        errs, notes = self.said({'addons/autoplay/autoplay.gd': own, 'addons/task_probe/task_probe.gd': own,
                                 'steps/bake.gd': own + 'var s = AudioStreamWAV.new()\n',
                                 'game/notes.gd': 'extends Node\n# static var health := 1.0\n'
                                                  'var hint := "func deal_damage(): AudioStreamGenerator"\n'
                                                  '"""\nstatic var hp = 1\n"""\nvar after := 1\n'})
        self.assertEqual(errs, [])
        self.assertEqual(len(notes), 1)

    def test_a_sound_made_at_run_time_is_named(self):
        errs, _ = self.said({'game/synth.gd': 'extends AudioStreamPlayer\n\nfunc _ready() -> void:\n'
                                              '\tvar wav := AudioStreamWAV.new()\n\tstream = wav\n',
                             'game/tone.gd': 'extends Node\nvar playback: AudioStreamGeneratorPlayback\n',
                             'scenes/Beep.tscn': '[gd_scene format=3]\n\n[sub_resource type="AudioStreamGenerator" '
                                                 'id="gen"]\n\n[node name="Beep" type="AudioStreamPlayer"]\n',
                             'scenes/Hit.tscn': '[gd_scene format=3]\n\n[ext_resource type="AudioStream" '
                                                'path="res://assets/hit.wav" id="1"]\n'})
        self.assertEqual(sorted(errs), [
            ('sound', 'game/synth.gd:4: AudioStreamWAV.new makes a sound at run time: import every sound as an audio '
                      'file (a clip, or a WAV a committed step script made), so it has a name'),
            ('sound', 'game/tone.gd:2: AudioStreamGenerator makes a sound at run time: import every sound as an audio '
                      'file (a clip, or a WAV a committed step script made), so it has a name'),
            ('sound', 'scenes/Beep.tscn:3: AudioStreamGenerator makes a sound at run time: import every sound as an '
                      'audio file (a clip, or a WAV a committed step script made), so it has a name')])

    def test_rules_only_cli(self):
        d = tempfile.mkdtemp(prefix='ggfk')
        self.addCleanup(shutil.rmtree, d, onerror=onerror)
        git(d, 'init', '-q')
        write(d, 'game/enemy.gd', 'extends Node\nvar hp: int = 3\n')
        write(d, 'Platform.json', '{"platform": "phone"}')
        git(d, 'add', '-A')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'validate-game.py'), d, '--rules-only'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith('INVALID  3 error(s)'), r.stdout)
        for what in ('x contract: combat without a take_damage method', 'x contract: combat without a call',
                     'x mobile: Platform.json must be'):
            self.assertIn(what, r.stdout)


# ---- the dataset ----------------------------------------------------------------------------------------------------
@unittest.skipUnless(HAS_LFS, 'git-lfs is not installed')
class Dataset(Base):
    def make_zip(self, mutate=None):
        self.made = getattr(self, 'made', 0) + 1   # a test may make several
        repo, ds = self.repo, os.path.join(self.tmp, f'ds{self.n}_{self.made}', SLUG)
        head = git(repo, 'rev-parse', 'HEAD')
        log = ['GIT-LOG 1']
        for line in git(repo, 'log', '--reverse', '--format=%H|%P|%an|%aI|%cn|%cI|%s').splitlines():
            h, p, an, ad, cn, cd, s = line.split('|')
            log += [f'commit {h}', f'Parents: {p}', f'Author: {an}', f'AuthorDate: {ad}', f'Committer: {cn}',
                    f'CommitDate: {cd}', '', f'    {s}', '']
        write(ds, 'git.log', '\n'.join(log) + '\n')
        shutil.copy(os.path.join(repo, 'workflow.jsonl'), os.path.join(ds, 'workflow.jsonl'))
        write(ds, 'Brief/brief.md', '# Brief\n\n' + 'Build a small kiln game. ' * 20)
        write(ds, 'Brief/design.md', '# Design\n\n' + 'Systems, scenes and scenarios. ' * 20)
        os.makedirs(os.path.join(ds, 'History'))
        git(repo, 'bundle', 'create', os.path.join(ds, 'History', f'{SLUG}.bundle'), 'main')
        lfs_bytes = n_lfs = 0
        for d, _, fs in os.walk(os.path.join(repo, '.git', 'lfs', 'objects')):
            for f in fs:
                if re.fullmatch(r'[0-9a-f]{64}', f):
                    write(ds, f'History/lfs/objects/{f[:2]}/{f[2:4]}/{f}', read(os.path.join(d, f), 'rb'))
                    n_lfs += 1
                    lfs_bytes += os.path.getsize(os.path.join(d, f))
        write(ds, 'History/sessions/messages.jsonl', json.dumps({'time': '2026-11-10T10:00:00Z', 'session_id': 'session_01',
                                                                  'role': 'user', 'text': 'Make the kiln game.'}) + '\n')
        write(ds, 'History/sessions/actions.jsonl', json.dumps({'time': '2026-11-10T10:00:05Z', 'session_id': 'session_01',
                                                                 'event': 'PostToolUse'}) + '\n')
        tasks_src = os.path.join(self.tmp, f'tasks{self.n}_{self.made}')
        os.makedirs(tasks_src)
        names = sorted(f'{SLUG}-{n}' for n in TASKS)
        for name in names:
            write(tasks_src, f'{name}.json', git(repo, 'show', f'tasks:Tasks/{name}.json'))
        subprocess.run([sys.executable, os.path.join(TOOLS, 'split-tasks.py'), tasks_src, os.path.join(ds, 'Tasks')],
                       check=True, capture_output=True)
        write(ds, 'Tasks/README.md', '# Tasks\n')
        for f in vg.git_ls(repo):
            write(ds, 'GodotProject/' + f, read(os.path.join(repo, f), 'rb'))
        write(ds, 'Build/KilnRun.exe', b'MZ' + b'\0' * 30)
        write(ds, 'Screenshots/hero.jpg', read(os.path.join(repo, 'Docs/screenshots/hero.jpg'), 'rb'))
        write(ds, f'Gameplay/{SLUG}_S1.mp4', b'\0\0\0\x18ftypmp42' + b'\0' * 64)   # a full delivery has a gameplay video
        sections = ['Requirements', 'Package contents', 'Play the game', 'Replay the creation process',
                    'Restore the git history', 'Tasks', 'Scenarios', 'Screenshots', 'Assets and licences', 'Integrity']
        write(ds, 'README.md', '# Kiln Run\n\nThis delivery is pending.\n\n' + ''.join(
            f'## {s}\n\n' + ('![hero](Screenshots/hero.jpg)\n\n' if s == 'Screenshots' else
                             f'1. Rush: Gameplay/{SLUG}_S1.mp4\n\n' if s == 'Scenarios' else 'Text.\n\n') for s in sections))
        m = {'layout': 'godot-dataset-layout/v1', 'game': SLUG, 'title': 'Kiln Run', 'version': '1.0', 'commit': head,
             'status': 'pending', 'variant': 'full', 'pending': ['ReplayScripts'],
             'scenarios': [{'file': f'Gameplay/{SLUG}_S1.mp4', 'scenario': 1, 'name': 'Rush', 'result': 'win', 'seconds': 30}],
             'replay_verification': None,
             'build': {'config': 'Release', 'commit': head, 'exe': 'Build/KilnRun.exe'},
             'history': {'bundle': f'History/{SLUG}.bundle', 'head': head,
                         'commits': int(git(repo, 'rev-list', '--count', 'main')), 'refs': ['refs/heads/main'],
                         'lfs_objects': n_lfs, 'lfs_bytes': lfs_bytes, 'authors_anonymised': True,
                         'sessions': {n: {'file': f'History/sessions/{n}.jsonl', 'rows': 1} for n in ('messages', 'actions')}},
             'brief': {'brief': 'Brief/brief.md', 'design': 'Brief/design.md'},
             'tasks': {'count': len(names), 'names': names, 'schema': 'game-task/1'}}
        if mutate:
            mutate(m, ds)
        files = []
        for d, _, fs in os.walk(ds):
            for f in fs:
                rel = os.path.relpath(os.path.join(d, f), ds).replace('\\', '/')
                if rel.startswith('History/lfs/objects/'):
                    continue
                data = read(os.path.join(d, f), 'rb')
                files.append({'path': rel, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        m.update(files=files, totals={'files': len(files), 'bytes': sum(f['bytes'] for f in files)})
        write(ds, 'manifest.json', json.dumps(m, indent=1))
        z = os.path.join(repo, 'Dataset.pending.zip')
        with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED) as zf:
            for d, _, fs in os.walk(ds):
                for f in fs:
                    full = os.path.join(d, f)
                    zf.write(full, SLUG + '/' + os.path.relpath(full, ds).replace('\\', '/'))
        return z

    def said(self, mutate=None):
        rep = vg.Report()
        vg.check_dataset(rep, self.make_zip(mutate), 'dataset')
        return errors(rep)

    def test_valid_dataset(self):
        z = self.make_zip()
        rep = vg.Report()
        vg.check_dataset(rep, z, 'dataset')
        self.assertEqual(errors(rep), [])
        notes = ' '.join(m for s, a, m in rep.items)
        self.assertIn('5 task(s)', notes)
        self.assertIn('LFS objects referenced', notes)
        if shutil.which('powershell') or shutil.which('pwsh'):
            # The layout check probes gameplay videos with the ffprobe it finds: the machine root's pinned ffmpeg, else
            # PATH. A scratch root keeps the machine's ffmpeg away from the stub video above (the probe is then noted
            # as skipped); an ffprobe on PATH would still probe the stub, which is no video.
            if shutil.which('ffprobe'):
                self.skipTest('an ffprobe on PATH would probe the stub gameplay video')
            with unittest.mock.patch.dict(os.environ, {'GGF_ROOT': self.tmp, 'GGF_CONFIG': os.path.join(self.tmp, 'none.json')}):
                rep = vg.Report()
                vg.run_layout_validator(rep, z, False)
            self.assertEqual(errors(rep), [])
            self.assertTrue(any('PENDING' in m for s, a, m in rep.items), rep.items)

    def test_sessions_required(self):
        """A game without History/sessions/messages.jsonl or actions.jsonl, or with one of them empty, is rejected."""
        for name in ('messages', 'actions'):
            def missing(m, ds):
                os.remove(os.path.join(ds, 'History', 'sessions', f'{name}.jsonl'))
            self.assertIn(f'no {name}.jsonl: a game is rejected without its creation sessions (package it again where '
                          'they were recorded)', self.said(missing))

            def empty(m, ds):
                write(ds, f'History/sessions/{name}.jsonl', '\n')
            self.assertEqual(self.said(empty), [f'{name}.jsonl holds no row: a game is rejected without its creation sessions'])

            def unlisted(m, ds):
                del m['history']['sessions'][name]
            self.assertEqual(self.said(unlisted), [f'$.history.sessions: missing "{name}"'])

    def test_dataset_errors(self):
        def mutate(m, ds):
            m['tasks']['count'] = 2
            shutil.rmtree(os.path.join(ds, 'Tasks', f'{SLUG}-{TASKS[1]}'))   # four tasks left, two of them medium
            for n, level in ((TASKS[2], 'medium'), (TASKS[3], None)):
                g = os.path.join(ds, 'Tasks', f'{SLUG}-{n}', 'task.json')
                t = dict(json.loads(read(g)), difficulty=level)
                write(ds, os.path.relpath(g, ds).replace('\\', '/'), json.dumps({k: v for k, v in t.items() if v is not None}))
            g = os.path.join(ds, 'Tasks', f'{SLUG}-fix-hero-hud', 'task.json')
            t = json.loads(read(g))
            t['milestones'] = []
            write(ds, os.path.relpath(g, ds).replace('\\', '/'), json.dumps(t))
            shutil.rmtree(os.path.join(ds, 'GodotProject', 'assets', 'third_party', 'kenney'))
            with open(os.path.join(ds, 'workflow.jsonl'), 'a', encoding='utf-8') as f:
                f.write(workflow_row(3, reason='Asked Claude to tidy the HUD') + '\n')
            os.remove(os.path.join(ds, 'GodotProject', 'project.godot'))
        rep = vg.Report()
        z = self.make_zip(mutate)
        vg.check_dataset(rep, z, 'dataset')
        errs = ' | '.join(errors(rep))
        for what in ("holds the grader's half (milestones)", 'manifest tasks (count, names) differ',
                     'banned name (?i)\\bclaude\\b x1', 'Tasks/: 4 task(s): a game ships at least 5',
                     f'Tasks/: 2 hard task(s): a game needs at least 4 hard tasks (medium: {SLUG}-{TASKS[3]}, {SLUG}-{TASKS[2]})'):
            self.assertIn(what, errs)
        self.assertIn('listed asset file not present: Crates: assets/third_party/kenney/', errs)
        if shutil.which('powershell') or shutil.which('pwsh'):
            rep = vg.Report()
            vg.run_layout_validator(rep, z, False)
            self.assertIn('GodotProject/ has no project.godot at its top', errors(rep))

    def test_gameplay_pending(self):
        """A game without a gameplay video is rejected: a full delivery never lists Gameplay/ as pending (a pending
        ReplayScripts/ stays allowed, as test_valid_dataset has it)."""
        def mutate(m, ds):
            shutil.rmtree(os.path.join(ds, 'Gameplay'))
            m.update(pending=['ReplayScripts', 'Gameplay'], scenarios=[])
        self.assertEqual(self.said(mutate), ['Gameplay/ is pending: a game is rejected without a gameplay video; record '
                                             'a scenario of the release commit and package again'])

    def test_a_mobile_dataset(self):
        """A mobile game's dataset: Platform.json in GodotProject/, the platform in the manifest, the APK beside the
        Windows player; without the APK the dataset is invalid; a desktop dataset names none."""
        def mobile(m, ds, apk=True):
            write(ds, 'GodotProject/Platform.json', '{"platform":"mobile","orientation":"portrait"}\n')
            m['platform'] = {'kind': 'mobile', 'orientation': 'portrait'}
            if apk:
                write(ds, 'Build/KilnRun.apk', b'PK\3\4' + b'\0' * 30)
                m['build'].update(apk='KilnRun.apk', package='com.kilnrun.game', version_code=1, version_name='1.0',
                                  min_sdk=26, target_sdk=34)
        self.assertEqual(self.said(mobile), [])
        self.assertEqual([m[:43] for m in self.said(lambda m, ds: mobile(m, ds, apk=False))],
                         ['a mobile game without its APK in Build/: a '])
        self.assertEqual(self.said(lambda m, ds: None), [])   # desktop: nothing of an APK

    def test_the_manifests_platform_is_the_projects(self):
        def said_desktop(m, ds):
            write(ds, 'GodotProject/Platform.json', '{"platform":"mobile","orientation":"portrait"}\n')
        self.assertEqual(self.said(said_desktop), ['platform says a desktop game, but GodotProject/Platform.json says mobile, portrait'])

        def said_mobile(m, ds):
            m['platform'] = {'kind': 'mobile', 'orientation': 'landscape'}
        self.assertIn('platform says mobile, landscape, but there is no GodotProject/Platform.json (a desktop game)',
                      self.said(said_mobile))

        def bad_file(m, ds):
            write(ds, 'GodotProject/Platform.json', '{"platform": "desktop"}')
        self.assertTrue(self.said(bad_file)[0].startswith('GodotProject/Platform.json must be'))

        def desktop_held(m, ds):
            m['platform'] = {'kind': 'desktop', 'orientation': 'landscape'}
        self.assertEqual(self.said(desktop_held),
                         ['platform: a mobile game says its orientation (landscape or portrait), a desktop game has none'])

    def test_session_rows_are_read_and_paired(self):
        """Every row of both session files is a JSON object in UTF-8 with its session_id and a time; the same sessions
        are in both files; a session's tool calls fall within an hour of its prompts and replies. All errors."""
        msg = lambda t, sid='session_01': json.dumps({'time': t, 'session_id': sid, 'role': 'assistant', 'text': 'Done.'}) + '\n'
        act = lambda t, sid='session_01': json.dumps({'time': t, 'session_id': sid, 'event': 'PostToolUse'}) + '\n'
        base_m = msg('2026-11-10T10:00:00Z')
        base_a = act('2026-11-10T10:00:05Z')
        cases = {
            'nul': (base_m, base_a.encode() + b'\x00\x00\x00\n', 'actions.jsonl: 1 row(s) that are not a JSON object: line 2 NUL bytes'),
            'escape': (base_m, base_a + '{"time": "2026-11-10T10:00:06Z", "session_id": "session_01", "text": "C:\\qa"}\n',
                       'actions.jsonl: 1 row(s) that are not a JSON object: line 2 a bad escape'),
            'cut': (base_m, base_a + '{"time": "2026-11-10T10:00:06Z", "session_id": "session_01", "text": "cut', 'line 2 a cut row'),
            'cut-mid': (base_m, base_a + '{"time": "2026-11-10T10:00:06Z", "session_id": "session_01", "text": "cut\r\n' + base_a,
                        'line 2 a cut row'),
            'glued': (base_m, base_a + '{"time": "2026-11-10T10:00:06Z", "session_id": "session_01", "text": "cut' + base_a,
                      'line 2 a cut row'),
            'notjson': (base_m, base_a + '{"time": "2026-11-10T10:00:06Z", "session_id": "session_01", oops}\n' + base_a,
                        'line 2 not JSON'),
            'utf8': (base_m, base_a.encode() + b'{"time": "2026-11-10T10:00:06Z", "session_id": "session_01", "t": "\xff"}\n',
                     'line 2 not UTF-8'),
            'untimed': (base_m + '{"session_id": "session_01", "role": "user", "text": "x"}\n', base_a,
                        'messages.jsonl: 1 row(s) without a session_id and a time that parses: line 2 no time'),
            'unpaired': (base_m, base_a + act('2026-11-10T10:10:00Z', 'session_02'), 'session session_02: 1 tool call(s)'),
            'span': (base_m, base_a + act('2026-11-10T11:00:06Z'), 'session session_01: tool calls'),
        }
        for case, (messages, actions, want) in cases.items():
            def mutate(m, ds):
                rewrite(m, ds, 'History/sessions/messages.jsonl', messages)
                rewrite(m, ds, 'History/sessions/actions.jsonl', actions)
            self.n = f'rows-{case}'
            rep = vg.Report()
            vg.check_dataset(rep, self.make_zip(mutate), 'dataset')
            self.assertTrue(any(want in e for e in errors(rep)), (case, errors(rep)))
        def fine(m, ds):   # rows out of order, an offset, a redacted empty summary, a call within the hour
            rewrite(m, ds, 'History/sessions/messages.jsonl', base_m + msg('2026-11-10T12:30:00+02:00') + msg('2026-11-10T09:30:00Z')
                    + json.dumps({'time': '2026-11-10T10:00:01Z', 'session_id': 'session_01', 'role': 'thinking', 'text': '',
                                  'redacted': True}) + '\n')
            rewrite(m, ds, 'History/sessions/actions.jsonl', base_a + act('2026-11-10T11:29:00Z') + act('2026-11-10T08:31:00Z'))
        self.n = 'rows-fine'
        rep = vg.Report()
        vg.check_dataset(rep, self.make_zip(fine), 'dataset')
        self.assertFalse([e for e in errors(rep) if 'session' in e or 'row(s)' in e], errors(rep))

    def test_third_party_files_listed_and_credited(self):
        """Every third-party asset named in ThirdPartyNotices.md, every vendor a path names credited there, and every
        third party's file (a file naming a vendor, a licence file) covered by an asset of assets.manifest.json."""
        notices = 'GodotProject/Docs/ThirdPartyNotices.md'
        def uncredited(m, ds):
            rewrite(m, ds, notices, '# Third-party notices\n\nNothing yet.\n')
        self.n = 'tp-notices'
        rep = vg.Report()
        vg.check_dataset(rep, self.make_zip(uncredited), 'dataset')
        self.assertTrue(any('does not name 1 third-party asset(s)' in e for e in errors(rep)), errors(rep))
        content = 'assets/'
        for case, rel, want in (('vendor', content + 'Art/SyntyPolygonCity/road.png', 'name Synty'),
                                ('licence', content + 'Fonts/Barlow-OFL.txt', '(licence files) no asset of assets.manifest.json covers'),
                                ('freesound', content + 'Audio/fs_330601_beep.wav', '(Freesound) no asset'),
                                ('pack', 'assets/third_party/rivers/Models/boat.bin', 'GodotProject/assets/third_party/rivers/ (1 files): a pack no asset of assets.manifest.json covers')):
            def mutate(m, ds, rel=rel):
                rewrite(m, ds, 'GodotProject/' + rel, b'bytes')
            self.n = f'tp-{case}'
            rep = vg.Report()
            vg.check_dataset(rep, self.make_zip(mutate), 'dataset')
            self.assertTrue(any(want in e for e in errors(rep)), (case, errors(rep)))

    def test_cli_with_zip(self):
        self.make_zip()
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'validate-game.py'), self.repo, '--no-layout'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class NoToolCalls(unittest.TestCase):
    """A session's stretch of over an hour with no tool call of it, in which a commit of the History/ bundle was made
    between two of its prompts or replies with no tool call of any session between them, is an error (the commit
    times read from the bundle, as the packager's check reads them)."""
    T = 1763200000   # the commits' time (2025-11-15 09:46:40 UTC)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ntc')
        src = os.path.join(self.tmp, 'src')
        os.makedirs(src)
        env = dict(os.environ, GIT_AUTHOR_NAME='dev_01', GIT_AUTHOR_EMAIL='dev_01', GIT_COMMITTER_NAME='dev_01',
                   GIT_COMMITTER_EMAIL='dev_01')
        git = lambda *a, **k: subprocess.run(['git', '-C', src, *a], check=True, capture_output=True, **k)
        git('init', '-q', '-b', 'main')
        for i, t in enumerate((self.T - 60, self.T + 60)):
            with open(os.path.join(src, 'README.md'), 'w') as f:
                f.write(f'{i}\n')
            git('add', 'README.md')
            git('commit', '-q', '-m', f'step {i}', env=dict(env, GIT_AUTHOR_DATE=f'@{t} +0000', GIT_COMMITTER_DATE=f'@{t} +0000'))
        os.makedirs(os.path.join(self.tmp, 'ds', 'History', 'sessions'))
        git('bundle', 'create', os.path.join(self.tmp, 'ds', 'History', 'game.bundle'), '--all')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def errors_of(self, said, called, more=((), ())):
        """The errors of one session's prompts and replies at `said` and tool calls at `called` (seconds after the
        commits' time), and a second session's at `more`."""
        when = lambda s: vg.datetime.datetime.fromtimestamp(self.T + s, vg.datetime.timezone.utc).isoformat()
        row = lambda s, sid, **k: json.dumps(dict(time=when(s), session_id=sid, **k)) + '\n'
        rows = {'messages.jsonl': [row(s, 'session_01', role='assistant', text='Done.') for s in said]
                + [row(s, 'session_02', role='assistant', text='Done.') for s in more[0]],
                'actions.jsonl': [row(s, 'session_01', event='PostToolUse') for s in called]
                + [row(s, 'session_02', event='PostToolUse') for s in more[1]]}
        for name, lines in rows.items():
            with open(os.path.join(self.tmp, 'ds', 'History', 'sessions', name), 'w') as f:
                f.write(''.join(lines))
        rep = vg.Report()
        vg.check_sessions(rep, 'dataset', vg.DatasetView(os.path.join(self.tmp, 'ds')),
                          {'history': {'bundle': 'History/game.bundle'}})
        return [m for sev, _a, m in rep.items if sev == 'error']

    def test_work_without_tool_calls_is_an_error(self):
        for said, called in (([-5400, -600, 600, 5400], [-5400, 5400]),   # between two tool calls
                             ([-5400, -600, 600], [-5400]),                # after the last: the prompts go on
                             ([-5400, -600, 600, 5000], [5400])):          # before the first
            errs = self.errors_of(said, called)
            self.assertTrue(any('session session_01: no tool call from' in e and 'with 2 commit(s)' in e for e in errs),
                            (said, called, errs))

    def test_idle_time_and_commits_beside_a_tool_call_are_fine(self):
        for said, called, more in (([600, 4000, 9000], [600, 9000], ((), ())),               # no commit: idle time
                                   ([-5400, -600, 600, 5400], [-5400, 70, 5400], ((), ())),  # a call's own commits
                                   ([-5400, -600, 600, 5400], [-5400, -50, 50, 7000], ((), ())),  # a turn's end, then
                                   ([-5400, -600, 600, 5400], [-5400, 5400], ([-90, 90], [-30, 70])),  # another session
                                   ([-1800, -600, 600, 1800], [-1800, 1800], ((), ()))):     # an hour at most
            self.assertEqual(self.errors_of(said, called, more), [], (said, called, more))


if __name__ == '__main__':
    unittest.main()


class Seen(unittest.TestCase):
    """A `seen` measure (text a model reads from a named shot; docs/task-probes.md 2.22) and the grader's rules for it,
    as the Unreal factory has them."""
    SCHEMA = vg.SCHEMAS['game-task']
    PLAY = {'name': 'three_hits', 'seconds': 10,
            'inputs': [{'t': 1.0, 'key': '<Keyboard>/j', 'press': True}, {'t': 1.1, 'key': '<Keyboard>/j', 'press': False},
                       {'t': 3.6, 'shot': 'combo'}, {'t': 6.0, 'shot': 'later'}, {'t': 8.0, 'shot': 'last'}]}

    def full(self, *checks):
        """The validator tests' whole task; given `checks`, its build and boot milestones and then those checks
        alone."""
        t = task('a' * 40, 'b' * 40)
        if checks:  # the build and the boot, then these alone
            t['milestones'] = [m for m in t['milestones'] if m['name'] in ('builds', 'boots')] + [
                {'name': 'fixed', 'checks': list(checks)}]
        return t

    def check(self, measure, play=None, expect=None, **over):
        return dict({'name': 'combo_shows', 'kind': 'probe', 'describe': 'The combo counter drawn on the HUD reads 3',
                     'play': self.PLAY if play is None else play, 'measure': dict({'probe': 'seen'}, **measure),
                     'expect': expect or {'op': '>=', 'value': 3}}, **over)

    def errors(self, measure, play=None, expect=None):
        c = self.check(measure, play, expect)
        return (list(vg.check_schema(c, self.SCHEMA['$defs']['Probe'], self.SCHEMA))
                + vg.probe_errors(c, {'commit': 'a', 'reference': 'b'}, 'b', {}))

    def test_the_shapes_the_lab_takes(self):
        for measure in ({'shot': 'combo', 'rect': [0.70, 0.04, 0.98, 0.16], 'read': 'number'},
                        {'shot': 'combo', 'read': 'number'},                        # no rect: the whole frame
                        {'shot': 'combo', 'read': 'text', 'match': r'COMBO\s*x?3'},
                        {'shot': 'combo', 'read': 'clock', 'rect': [0.4, 0.0, 0.6, 0.02]},
                        {'shot': ['combo', 'later'], 'read': 'number', 'agg': 'rises'},
                        {'shot': ['combo', 'later', 'last'], 'read': 'clock', 'agg': 'delta'}):
            self.assertEqual(self.errors(measure), [], measure)
        for expect in ({'op': '>=', 'calibrate': 0.5}, {'op': '>=', 'start_plus': 1}, {'op': '==', 'value': 1}):
            self.assertEqual(self.errors({'shot': 'combo', 'read': 'number'}, expect=expect), [], expect)

    def test_the_schema_refuses_what_the_lab_refuses(self):
        for measure in ({'shot': 'Combo', 'read': 'number'}, {'shot': ['combo'], 'read': 'number', 'agg': 'max'},
                        {'shot': ['a', 'b', 'c', 'd', 'e'], 'read': 'number', 'agg': 'max'},
                        {'shot': 'combo', 'read': 'number', 'rect': [0, 0, 1.2, 1]},
                        {'shot': 'combo', 'read': 'number', 'rect': [0, 0, 1]},
                        {'shot': 'combo', 'read': 'words'}, {'read': 'number'}, {'shot': 'combo'},
                        {'shot': 'combo', 'read': 'text', 'match': ''},
                        {'shot': 'combo', 'read': 'text', 'match': 'x' * 201},
                        {'shot': ['combo', 'later'], 'read': 'number', 'agg': 'mean'},
                        {'shot': 'combo', 'read': 'number', 'window': [1, 2]},          # no other key
                        {'shot': 'combo', 'read': 'number', 'field': 'number'}):
            c = self.check(measure)
            self.assertTrue(list(vg.check_schema(c, self.SCHEMA['$defs']['Probe'], self.SCHEMA)), measure)

    def test_the_rules_the_schema_cannot_say(self):
        def said(measure, play=None):
            return vg.seen_errors('combo_shows', measure, self.PLAY if play is None else play)
        for play in ('look', 'drive'):
            self.assertEqual(said({'shot': 'combo', 'read': 'number'}, play),
                             [f'check combo_shows: a seen measure reads a named shot of a task play of its own, never of {play}'])
        self.assertEqual(said({'shot': 'menu', 'read': 'number'}),
                         ['check combo_shows: its play three_hits takes no shot named menu (a `shot` input)'])
        self.assertEqual(said({'shot': ['combo', 'menu'], 'read': 'number', 'agg': 'max'}),
                         ['check combo_shows: its play three_hits takes no shot named menu (a `shot` input)'])
        tight = 'check combo_shows: a seen rect is [x0, y0, x1, y1], at least 0.02 of the frame each way'
        self.assertEqual(said({'shot': 'combo', 'read': 'number', 'rect': [0.5, 0.5, 0.51, 0.9]}), [tight])
        self.assertEqual(said({'shot': 'combo', 'read': 'number', 'rect': [0.5, 0.5, 0.9, 0.515]}), [tight])
        self.assertEqual(said({'shot': 'combo', 'read': 'number', 'rect': [0.9, 0.5, 0.5, 0.9]}), [tight])
        self.assertEqual(said({'shot': 'combo', 'read': 'number', 'rect': [0.5, 0.5, 0.52, 0.52]}), [])
        match = 'check combo_shows: a seen measure takes `match` exactly when it reads text'
        self.assertEqual(said({'shot': 'combo', 'read': 'text'}), [match])
        self.assertEqual(said({'shot': 'combo', 'read': 'number', 'match': '3'}), [match])
        self.assertIn("isn't a regular expression", said({'shot': 'combo', 'read': 'text', 'match': '(3'})[0])
        listed = 'check combo_shows: a seen measure reads a list of shots as a number or a clock, with an `agg`'
        self.assertEqual(said({'shot': ['combo', 'later'], 'read': 'number'}), [listed])
        self.assertEqual(said({'shot': ['combo', 'later'], 'read': 'text', 'match': '3', 'agg': 'max'}), [listed])
        self.assertEqual(said({'shot': ['combo', 'combo'], 'read': 'number', 'agg': 'max'}),
                         ['check combo_shows: a seen measure names a shot twice'])
        self.assertEqual(said({'shot': 'combo', 'read': 'number', 'agg': 'max'}),
                         ['check combo_shows: a seen measure of one shot takes no `agg`'])
        self.assertEqual(said({'shot': 'combo', 'read': 'number'}), [])
        # a match that doesn't compile is said once, by these rules
        bad = self.errors({'shot': 'combo', 'read': 'text', 'match': '(3'})
        self.assertEqual(sum("isn't a regular expression" in e for e in bad), 1, bad)

    def test_a_task_with_one_validates_and_it_is_no_outcome(self):
        """A seen probe is a visual check, read by a model like a judge's: it gates in the task check but is no
        outcome the grader decides itself, neither among the three of a long thread nor the weighted one a no-op must
        miss; it names nothing the reference may add, and takes no capture of the probe's own, so a render measure may
        share its play."""
        seen = self.check({'shot': 'combo', 'read': 'number'})
        self.assertEqual(vg.noop_errors({'milestones': [{'name': 'fix', 'checks': [seen]}]}),
                         ['no required outcome check carries weight, so no run can score'])
        hero = self.full()['milestones'][2]['checks'][0]
        self.assertEqual(vg.noop_errors({'milestones': [{'name': 'fix', 'checks': [seen, hero]}]}), [])
        rep = vg.Report()
        three = [dict(seen, name=f'seen_{i}', needs=['boots_clean']) for i in range(3)] + [hero]
        vg.check_task(rep, 'tasks', 't', self.full(*three), 'g', None)
        self.assertIn('t: 1 required outcome probe(s) outside still_works, fewer than 3 (a required probe of weight 0 '
                      'is a guard, not an outcome) (godot-write-tasks section 1: only long threads of multiple edits)',
                      [m for _s, _a, m in rep.items], "three seen probes and one other: one outcome")
        render = {'name': 'budget', 'kind': 'probe', 'describe': 'Draw calls stay in budget', 'play': self.PLAY,
                  'measure': {'probe': 'render', 'field': 'draw_calls', 'agg': 'max'}, 'expect': {'op': '<=', 'value': 700}}
        t = {'milestones': [{'name': 'fix', 'checks': [self.check({'shot': 'combo', 'read': 'number'}), render]}]}
        self.assertEqual(vg.task_semantic_errors(t), [])
        self.assertEqual(vg.render_errors(t['milestones'][0]['checks']), [])
        self.assertEqual(vg.probe_names(t['milestones'][0]['checks'][0]), (set(), set()))

    def test_a_seen_probe_alone_is_no_required_probe(self):
        """As the grader's dataset format: a task needs a required probe besides its visual checks (a seen probe is a
        model's reading)."""
        def said(*checks):
            rep = vg.Report()
            vg.check_task(rep, 'tasks', 't', self.full(*checks), 'g', None)
            return [m for sev, _a, m in rep.items if sev == 'error' and 'no required probe check' in m]
        seen = self.check({'shot': 'combo', 'read': 'number'}, needs=['boots_clean'])
        self.assertEqual(len(said(seen)), 1)
        self.assertIn("a seen probe is a model's reading", said(seen)[0])
        self.assertEqual(len(said(seen, self.full()['milestones'][2]['checks'][0])), 0)
        self.assertTrue(vg.is_seen(seen))
        self.assertFalse(vg.is_seen(dict(seen, measure={'probe': 'ui', 'field': 'number'})))

class UnpackedSize(unittest.TestCase):
    def test_a_dataset_that_unpacks_past_the_bound_is_refused_unread(self):
        """A dataset whose files unpack to more than MAX_UNPACKED in all (a zip's sizes as its directory says them, or
        a folder's files) is refused before any file in it is read; one at the bound is checked as ever."""
        tmp = tempfile.mkdtemp(prefix='unpacked')
        try:
            folder = os.path.join(tmp, 'g')
            os.makedirs(folder)
            with open(os.path.join(folder, 'manifest.json'), 'w', encoding='utf-8') as f:
                f.write('{}')
            z = os.path.join(tmp, 'g.zip')
            with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED) as zf:
                zf.writestr('g/manifest.json', '{}')
                zf.writestr('g/git.log', 'x' * 100_000)
            for path, size in ((folder, 2), (z, 100_002)):
                with unittest.mock.patch.object(vg, 'MAX_UNPACKED', size - 1):
                    rep = vg.Report()
                    vg.check_dataset(rep, path, 'dataset')
                    found = [m for s, a, m in rep.items if s == 'error']
                    self.assertEqual(len(found), 1, found)   # nothing else is read
                    self.assertTrue(found[0].startswith('the files unpack to '), found)
                with unittest.mock.patch.object(vg, 'MAX_UNPACKED', size):
                    rep = vg.Report()
                    vg.check_dataset(rep, path, 'dataset')
                    found = [m for s, a, m in rep.items if s == 'error']
                    self.assertFalse([m for m in found if m.startswith('the files unpack to ')], found)
                    self.assertTrue(found, 'checked as ever: its manifest is empty')
            self.assertEqual(vg.MAX_UNPACKED, 256 << 30)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
