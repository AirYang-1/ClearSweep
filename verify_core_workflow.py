"""Exercise actual HKCU registration/uninstall/recycle/restore using only an owned test app."""
from pathlib import Path
from datetime import datetime
import json,os,shutil,subprocess,time,uuid,winreg
from string import ascii_uppercase
from PySide6.QtCore import QCoreApplication
from qt_app import Backend,native
from operations import HiddenListings, OperationJournal
from bridge_client import invoke
from space_analysis import scan_space
from threading import Event

base=Path(__file__).parent;identity=uuid.uuid4().hex
run=base/'workflow-verification'/('ClearSweep-E2E-'+identity);install=run/'installed';install.mkdir(parents=True)
(run/'fixture-owner.txt').write_text(identity,encoding='ascii');(install/'fixture-data.txt').write_text(identity,encoding='ascii')
for target in (run/'helper.exe',install/'uninstall.exe'):shutil.copyfile(base/'fixtures/InstalledFixture.exe',target)
prefix=r'Software\Microsoft\Windows\CurrentVersion\Uninstall'+'\\'
keys=[prefix+'ClearSweep.E2E.'+identity,prefix+'ClearSweep.E2E.Orphan.'+identity]
keyword_keys=[]
app_path_name='ClearSweep.E2E.'+identity+'.exe'
app_path_key=r'Software\Microsoft\Windows\CurrentVersion\App Paths'+'\\'+app_path_name
shell_key=r'Software\Classes\Directory\Background\shell'+'\\ClearSweep.E2E.'+identity
startup_key=r'Software\Microsoft\Windows\CurrentVersion\Run'
startup_name='ClearSweep.E2E.'+identity
startup_command='"'+str(run/'helper.exe')+'"'
checks=[]
app=QCoreApplication([]);backend=Backend();errors=[];backend.operationFailed.connect(lambda title,message:errors.append(message))
backup_root = Path(os.environ['LOCALAPPDATA']) / 'ClearSweep' / 'FileBackups'
backend._journal = OperationJournal(run / 'Operations', backup_root)
backend._hidden_listings = HiddenListings(run / 'HiddenListings.json')
file_backup = None
def check(condition,name):
    assert condition,name
    checks.append(name)
def exists(key):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key,0,winreg.KEY_READ|winreg.KEY_WOW64_64KEY):return True
    except FileNotFoundError:return False
def register(key,name,location,command):
    assert not exists(key),'Fixture key already exists'
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,key,0,winreg.KEY_WRITE|winreg.KEY_WOW64_64KEY) as record:
        for field,value in dict(DisplayName=name,DisplayVersion='1.0',Publisher='ClearSweep verification',InstallLocation=str(location),UninstallString=command,InstallDate=datetime.now().strftime('%Y%m%d'),ClearSweepFixture=identity).items():winreg.SetValueEx(record,field,0,winreg.REG_SZ,value)
def startup_value():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,startup_key,0,winreg.KEY_READ|winreg.KEY_WOW64_64KEY) as record:
            return winreg.QueryValueEx(record,startup_name)
    except FileNotFoundError:
        return None
def set_startup(kind):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,startup_key,0,winreg.KEY_WRITE|winreg.KEY_WOW64_64KEY) as record:
        winreg.SetValueEx(record,startup_name,0,kind,startup_command)
def wait_until(predicate):
    deadline=time.monotonic()+35
    while time.monotonic()<deadline:
        app.processEvents();time.sleep(.02)
        if errors:raise AssertionError(errors)
        if predicate():return
    raise AssertionError('Workflow timed out: '+backend.status)
def inventory():
    data=native('inventory');check(not data['warnings'],'unrestricted inventory read')
    backend._completed('inventory',data,'');return data['apps']
try:
    keyword_root=run/'keyword-search'
    keyword_folder=keyword_root/'folder'
    excluded_folder=keyword_root/'excluded'
    outside=run/'outside-keyword-search'
    for folder in (keyword_folder,excluded_folder,outside):
        folder.mkdir(parents=True)
        (folder/'样本-Hit.txt').write_text(identity,encoding='utf-8')
    alias=keyword_root/'linked'
    made_junction=subprocess.run(['cmd.exe','/d','/c','mklink','/J',str(alias),str(outside)],
                                capture_output=True,timeout=10)
    check(made_junction.returncode==0 and alias.is_junction(),'owned directory junction for scan-boundary test')
    scope_rule=str(excluded_folder)
    native('change-exclusion',kind='path',operation='add',value=scope_rule)
    try:
        file_results=native('keyword-search',kind='file',scope=str(keyword_root),query='样本-hit',view='')
        check([row['path'] for row in file_results['items']]==[str(keyword_folder/'样本-Hit.txt')]
              and file_results['excluded']==1 and file_results['skipped']==1,
              'file keyword scan handles Chinese and case, excludes matching subtree and skips junctions')
        file_path_results=native('keyword-search',kind='file',scope=str(keyword_root),query='folder/样本',view='')
        check(len(file_path_results['items'])==1 and file_path_results['items'][0]['scope']=='路径命中',
              'file search supports a relative path and reports the matching evidence')
        stopped=Event()
        cancel=invoke('keyword-search',kind='file',scope=str(keyword_root),query='样本',
                      scan_stop=stopped,scan_progress=lambda stage,count:stopped.set())
        check(cancel['scan']['cancelled'],'keyword control sends a stop request to the native scanner')
        for index in range(252):
            (keyword_folder/f'cap-{index:03d}.txt').touch()
        limit=native('keyword-search',kind='file',scope=str(keyword_folder),query='cap-',view='')
        check(len(limit['items'])==250 and '上限' in limit['limit'],'limited keyword results report truncation')
    finally:
        native('change-exclusion',kind='path',operation='remove',value=scope_rule)
        if alias.is_junction():
            alias.rmdir()
        for item in keyword_folder.glob('cap-*.txt'):
            item.unlink()
        for folder in (keyword_folder,excluded_folder,outside):
            (folder/'样本-Hit.txt').unlink()
            folder.rmdir()
        keyword_root.rmdir()

    search_key=r'Software\ClearSweepKeywordVerification-'+identity
    keyword_keys=[search_key+r'\ExcludedHit',search_key+r'\Other',search_key]
    register(search_key,'Keyword fixture',run,'')
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,keyword_keys[0],0,winreg.KEY_WRITE) as entry:
        winreg.SetValueEx(entry,'ClearSweepFixture',0,winreg.REG_SZ,identity)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,keyword_keys[1],0,winreg.KEY_WRITE) as entry:
        winreg.SetValueEx(entry,'ClearSweepFixture',0,winreg.REG_SZ,identity)
        winreg.SetValueEx(entry,'Keyword-HIT',0,winreg.REG_SZ,'marker-secret')
    reg_scope='HKCU\\'+search_key
    reg_rule=reg_scope+r'\ExcludedHit'
    native('change-exclusion',kind='registry',operation='add',value=reg_rule)
    try:
        for view in ('Registry32','Registry64'):
            registered=native('keyword-search',kind='registry',scope=reg_scope,query='hit',view=view)
            check(registered['excluded']==1 and len(registered['items'])==1
                  and registered['items'][0]['name']=='Keyword-HIT' and registered['items'][0]['view']==view
                  and registered['items'][0]['kind']=='注册表数值',
                  'registry keyword search matches the value name and respects scope and exclusions in '+view)
        hidden_data=native('keyword-search',kind='registry',scope=reg_scope,query='marker-secret',view='Registry64')
        registry_path=native('keyword-search',kind='registry',scope=reg_scope,
                             query=reg_scope+r'\Other',view='Registry64')
        check(not hidden_data['items'] and len(registry_path['items'])==1
              and registry_path['items'][0]['kind']=='注册表键',
              'registry search matches an HKCU key path and leaves private value data out of results')
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,keyword_keys[1],0,winreg.KEY_READ) as entry:
            check(winreg.QueryValueEx(entry,'Keyword-HIT')[0]=='marker-secret',
                  'keyword scan preserves registry keys and values')
    finally:
        native('change-exclusion',kind='registry',operation='remove',value=reg_rule)

    register(keys[0],'ClearSweep Verification '+identity,install,'"'+str(install/'uninstall.exe')+'" --uninstall "'+str(run)+'"')
    target=next(item for item in inventory() if item['key'].casefold()==keys[0].casefold())
    register(keys[1],'ClearSweep Shared Verification '+identity,install,target['command'])
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,keys[1],0,winreg.KEY_SET_VALUE|winreg.KEY_WOW64_64KEY) as record:
        winreg.SetValueEx(record,'SystemComponent',0,winreg.REG_DWORD,1)
    directory = native('rescue',path=str(install))
    owned = [row for row in directory['items'] if row['app']['key'].casefold() in {key.casefold() for key in keys}]
    check(directory['kind']=='目录' and len(owned)==2 and sum(row['canUninstall'] for row in owned)==1
          and sum(row['canReview'] for row in owned)==1, 'rescue preserves shared and protected directory matches')
    winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,keys[1],winreg.KEY_WOW64_64KEY)
    check(not native('rescue',path=str(run/'helper.exe'))['items'], 'an executable outside registered paths is not guessed')
    shortcut = run/'Launch fixture.lnk'
    powershell = Path(os.environ['WINDIR'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    created = subprocess.run([str(powershell),'-NoProfile','-NonInteractive','-Command',
        '$shell=New-Object -ComObject WScript.Shell; $link=$shell.CreateShortcut($env:CLEARSWEEP_TEST_LINK); '
        '$link.TargetPath=$env:CLEARSWEEP_TEST_EXE; $link.Save()'],
        env=dict(os.environ,CLEARSWEEP_TEST_LINK=str(shortcut),CLEARSWEEP_TEST_EXE=str(install/'uninstall.exe')),
        capture_output=True,timeout=15)
    check(created.returncode==0 and shortcut.is_file(), 'owned Windows shortcut fixture created')
    backend.navigate(6);backend.locateRescuePath(str(shortcut));wait_until(lambda:not backend.busy)
    result=backend.rescueResult
    check(result['kind']=='快捷方式' and Path(result['target'])==install/'uninstall.exe' and bool(result['signature']),
          'shortcut resolves its local EXE and reports its signature assessment')
    check(not backend.rescueSelected and not backend._pending and exists(keys[0]), 'rescue leaves candidate selection to the user')
    backend.selectRescueMatch(target['id'])
    check('路径与登记的卸载程序一致' in backend.rescueSelected['evidence'], 'EXE match includes exact uninstaller evidence')
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,keys[0],0,winreg.KEY_SET_VALUE|winreg.KEY_WOW64_64KEY) as record:
        winreg.SetValueEx(record,'DisplayVersion',0,winreg.REG_SZ,'2.0')
        try:
            native('uninstall',app=backend.rescueSelected['app'],fromRescue=True)
        except RuntimeError as error:
            check('版本或发布者已变化' in str(error) and (install/'uninstall.exe').exists(), 'stale rescue version blocks launch')
        else:
            raise AssertionError('An outdated rescue registration must not launch')
        finally:
            winreg.SetValueEx(record,'DisplayVersion',0,winreg.REG_SZ,target['version'])
    # Restoring the value also changed the key's last-write stamp.
    backend.locateRescuePath(str(shortcut));wait_until(lambda:not backend.busy)
    backend.selectRescueMatch(target['id'])
    data_file=next(row for row in scan_space(str(install),Event(),lambda _:None)['files'] if Path(row['path']).name=='fixture-data.txt')
    try:
        native('space-recycle',path=data_file['path'],bytes=data_file['bytes'],modified=data_file['modified'])
    except RuntimeError as error:
        check('已安装软件' in str(error) and (install/'fixture-data.txt').exists(),'disk cleanup protects files in registered installation directories')
    else:
        raise AssertionError('disk cleanup removed a registered app file')
    backend.useRescueMatch('review');wait_until(lambda:not backend.busy)
    check(backend.page==1 and backend._target['id']==target['id'] and all(not row['selected'] for row in backend.residuals),
          'rescue opens the existing residual review for the selected registration')
    backend.navigate(6)
    backend.useRescueMatch('uninstall');check(backend._pending[0]=='uninstall' and backend._pending[1]['fromRescue'],
          'rescue uninstall uses the standard confirmation and requests a fresh registry check')
    backend.cancel();check(exists(keys[0]) and (install/'uninstall.exe').exists(),'cancel leaves fixture installed')
    backend.useRescueMatch('uninstall');backend.accept();wait_until(lambda:not backend.busy and backend._pending and backend._pending[0]=='show-cleanup')
    check((run/'uninstalled.receipt').read_text()==identity and not exists(keys[0]) and not (install/'uninstall.exe').exists(),'child uninstaller completes and unregisters owned app')
    backend.accept();check(backend.page==1 and backend._target['id']==target['id'],'review retains original app after inventory refresh')
    folder=next(i for i,candidate in enumerate(backend._residuals) if Path(candidate['path'])==install)
    check("卸载前已记录" in backend._residuals[folder]["evidence"], 'uninstall retains evidence for the owned directory')
    check(backend._residuals[folder]["canClean"] and backend._residuals[folder]["bytes"] == len(identity), 'validated residual reports actual file size')
    check(all(not candidate['selected'] for candidate in backend._residuals),'residuals are unselected by default')
    file_index = next(i for i,row in enumerate(backend.residuals) if row['kind']=='文件')
    backend.toggleResidual(file_index, True)
    check(backend.residuals[file_index]['parent']==str(install) and not backend.residuals[file_index]['selected'],
          'direct file preview belongs to its verified directory and is not a separate recycle target')
    backend.recycle();check(backend._pending is None and install.exists(),'unselected residue is not processed')
    backend.toggleResidual(folder,True);backend.recycle();backend.cancel();check(install.exists(),'cancel keeps selected residue')
    failed_batch = uuid.uuid4().hex
    with (install/'fixture-data.txt').open('r+b'):
        failed = native('recycle', receipts=True, fileBatch=failed_batch, paths=[str(install)],
                        stamps={str(install):backend._residuals[folder]["stamp"]}, **backend._cleanup_payload())
    check('尚未开始回收' in failed['error'] and not failed['items'] and not failed['backups']
          and (install/'fixture-data.txt').read_text() == identity, 'unreadable backup source stops recycle and preserves originals')
    failed_folder = backup_root / failed_batch
    if failed_folder.is_dir() and not failed_folder.is_junction() and not failed_folder.is_symlink() and not any(failed_folder.iterdir()):
        failed_folder.rmdir()
    backend.recycle();backend.acceptWithBackup();wait_until(lambda:not backend.busy and not install.exists())
    check(not install.exists(),'confirmed residue enters Recycle Bin')
    entries, skipped = backend._journal.list_entries()
    recovered, uninstalled = entries
    check(skipped == 0 and uninstalled['action'] == 'uninstall' and recovered['action'] == 'recycle'
          and recovered['group'] == uninstalled['id'], 'uninstall history links the actual recycle result')
    check(recovered['state'] == '完成' and len(recovered['items']) == 2
          and recovered['items'][0]['path'] == str(install) and recovered['items'][0]['backup'],
          'native recycle receipt is available in recovery history')
    snapshot = recovered['items'][1]
    file_backup = backup_root / recovered['fileBatch'] / snapshot['backupId']
    saved = file_backup / 'files' / 'fixture-data.txt'
    check(snapshot['kind'] == '独立文件备份' and Path(snapshot['backup']) == file_backup
          and saved.read_text() == identity, 'verified independent copy is available beside recycle receipt')
    recycle_receipt = recovered['items'][0]
    backend.navigate(5)
    backend.selectHistory(recovered['id'])
    wait_until(lambda: backend.recoveryStatuses.get('states') != ['checking', 'checking'])
    check(backend.recoveryStatuses == dict(record=recovered['id'], states=['present', 'present']),
          'live status identifies the real recycled item and available independent backup')
    recycle_path = Path(recycle_receipt['backup'])
    foreign = recycle_path.parent.parent / 'S-1-5-18' / recycle_path.name
    check(native('recovery-status', items=[dict(recycle_receipt, backup=''), dict(recycle_receipt, backup=str(foreign))])
          == ['unknown', 'unknown'], 'old and other-account recycle receipts remain unverified')
    connected_drives = {drive.upper() for drive in os.listdrives()}
    absent_drive = next((letter for letter in reversed(ascii_uppercase) if letter + ':\\' not in connected_drives), None)
    if absent_drive:
        offline = absent_drive + recycle_receipt['backup'][1:]
        check(native('recovery-status', items=[dict(recycle_receipt, backup=offline)]) == ['offline'],
              'a disconnected volume is distinct from a removed recycle receipt')
    restore=subprocess.run([str(run/'helper.exe'),'--restore',str(run)],capture_output=True,text=True,timeout=15)
    check(restore.returncode==0 and (install/'fixture-data.txt').read_text()==identity,'recover original directory and bytes from Recycle Bin: '+restore.stderr)
    backend.refresh()
    wait_until(lambda: backend.recoveryStatuses.get('states') != ['checking', 'checking'])
    check(backend.recoveryStatuses == dict(record=recovered['id'], states=['missing', 'conflict']),
          'live status reflects removal from Recycle Bin and original path collision')
    restore_payload = dict(batch=recovered['fileBatch'], backupId=snapshot['backupId'], path=str(install))
    try:
        native('restore-files', **restore_payload)
    except RuntimeError as error:
        check('同名' in str(error) and (install/'fixture-data.txt').read_text() == identity,
              'original directory collision preserves both copies')
    else:
        raise AssertionError('Existing original path must block restore')
    (install/'fixture-data.txt').unlink()
    install.rmdir()
    for changed, reason in ((dict(restore_payload, backupId=uuid.uuid4().hex), '已不存在'),
                            (dict(restore_payload, path=str(run/'different-target')), '不匹配')):
        try:
            native('restore-files', **changed)
        except RuntimeError as error:
            check(reason in str(error) and not Path(changed['path']).exists(),
                  'restore rejects a missing backup or mismatched destination: ' + reason)
        else:
            raise AssertionError('Only an existing backup bound to its original destination can be restored')
    with saved.open('r+b') as file:
        file.write(b'!')
    try:
        native('restore-files', **restore_payload)
    except RuntimeError as error:
        check('校验失败' in str(error) and not install.exists(), 'damaged backup cannot publish a restored directory')
    else:
        raise AssertionError('Damaged backup must block restore')
    saved.write_text(identity, encoding='ascii')
    backend.navigate(5);backend.selectHistory(recovered['id'])
    wait_until(lambda:backend.recoveryStatuses.get('states')==['missing','present'])
    backend.openRecoveryItem(1)
    check(backend._pending and backend._pending[0] == 'restore-files' and not install.exists(),
          'restore requires a separate confirmation')
    backend.cancel();check(not install.exists(), 'cancel keeps original destination unchanged')
    backend.openRecoveryItem(1);backend.accept();wait_until(lambda:not backend.busy and install.exists())
    check((install/'fixture-data.txt').read_text() == identity and saved.read_text() == identity,
          'independent restore after Recycle Bin removal preserves bytes and backup')
    check(backend._journal.list_entries()[0][0]['group'] == uninstalled['id'], 'restoration is logged in the same operation group')
    backend.openMaintenance(0)
    backend.scanMaintenance()
    wait_until(lambda:not backend.busy)
    index=next(i for i,row in enumerate(backend.maintenanceRows) if row['id']==target['id'])
    check(backend.maintenanceRows[index]['path']==str(install) and
          all(row["kind"]=="历史安装目录" for row in backend._maintenance_rows),
          'history workspace finds inventoried directories within its scan scope')
    backend.reviewMaintenanceRow(index);wait_until(lambda:not backend.busy)
    check(not backend.maintenanceView and [row['path'] for row in backend.residuals if row['kind']=='文件夹']==[str(install)],
          'historical review only includes the recorded installation directory as a cleanup target')
    check(backend.residuals[0]['canClean'] and not backend.residuals[0]['selected'],'historical directory is eligible and unchecked')
    preview_link = install/'Preview.lnk'
    shutil.copyfile(shortcut,preview_link)
    try:
        preview = native('cleanup',historyId=target['id'])['items']
        check(any(row['kind']=='快捷方式' and row['path']==str(preview_link) and row['parent']==str(install)
                  and not row['canClean'] for row in preview), 'shortcut preview is grouped and keeps its owning directory')
    finally:
        preview_link.unlink()
    register(keys[0],target['name'],install,target['command'])
    check(not any(row['id']==target['id'] for row in native('maintenance')['items']),'reappearing installation suppresses stale history')
    backend.toggleResidual(0,True);backend.recycle()
    check(backend._pending[1]['historyId']==target['id'],'historical cleanup confirmation is bound to the saved identity')
    pending=backend._pending[1]
    backend.cancel()
    try:
        native('recycle',**pending)
    except RuntimeError:
        check(install.exists(),'reappearing registration also blocks a stale cleanup request')
    else:
        raise AssertionError('stale historical cleanup should be rejected')
    inventory()
    winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,keys[0],winreg.KEY_WOW64_64KEY)
    check(any(row['id']==target['id'] for row in native('maintenance')['items']),'refresh preserves matching history through a partial uninstall')

    backend.navigate(1)
    backend._review_directory(str(install)+'\\.')
    wait_until(lambda:not backend.busy)
    check(backend._cleanup_payload()==dict(manualPath=str(install),historyId=target['id'])
          and backend.residuals[0]['canClean'] and not backend.cleanCount,
          'manual review normalizes the path and binds a unique historical directory without selecting it')
    backend.toggleResidual(0,True);backend.recycle()
    approved=backend._pending[1]
    backend.cancel()
    check(approved['manualPath']==str(install) and approved['historyId']==target['id'] and install.exists(),
          'manual recycle confirmation retains the exact path and saved identity')
    register(keys[0],target['name'],install,target['command'])
    try:
        native('recycle',**approved)
    except RuntimeError as error:
        check('已安装软件' in str(error) and install.exists(), 'manual recycle blocks a newly registered owner')
    else:
        raise AssertionError('A newly registered owner must block manual recycle')
    backend.refresh();wait_until(lambda:not backend.busy)
    check(not backend.cleanCount and not backend._cleanup_payload()['historyId']
          and '已安装软件' in backend.residuals[0]['risk'], 'refresh clears stale selection and reports a current owner')
    winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,keys[0],winreg.KEY_WOW64_64KEY)
    recycled=native('recycle',receipts=True,**approved)
    check(not recycled['error'] and not install.exists() and recycled['items'][0]['path']==str(install),
          'verified manual directory uses the same native Recycle Bin flow')

    old=run/'Unrecorded 旧软件'
    old.mkdir()
    note=old/'fixture.txt'
    note.write_bytes(b'old files')
    old_preview=old/'Preview.lnk'
    shutil.copyfile(shortcut,old_preview)
    try:
        preview=native('cleanup',manualPath=str(old))
        check(not preview['historyId'] and not any(row['canClean'] or row['selected'] for row in preview['items'])
              and {row['kind'] for row in preview['items']}=={'文件夹','文件','快捷方式'}
              and preview['items'][0]['bytes']==note.stat().st_size+old_preview.stat().st_size
              and '归属待确认' in preview['items'][0]['risk'],
              'unknown path has measured contents and cannot be selected')
        for history in ('',target['id']):
            try:
                native('recycle',manualPath=str(old),historyId=history,paths=[str(old)])
            except RuntimeError as error:
                check('记录' in str(error) and note.is_file(), 'manual path cannot borrow recycle permission')
            else:
                raise AssertionError('An unknown path must remain untouched')
    finally:
        note.unlink()
        old_preview.unlink()
        old.rmdir()
    protected=native('cleanup',manualPath=os.environ['WINDIR'])
    check(len(protected['items'])==1 and not protected['items'][0]['canClean']
          and '受保护' in protected['items'][0]['risk'], 'protected folder is diagnosed without previewing contents')

    shared=run/'Shared history'
    shared.mkdir()
    shared_exe=shared/'uninstall.exe'
    shutil.copyfile(run/'helper.exe',shared_exe)
    try:
        for i,key in enumerate(keys):
            register(key,f'ClearSweep Shared History {i} {identity}',shared,'"'+str(shared_exe)+'"')
        inventory()
        for key in keys:
            winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,key,winreg.KEY_WOW64_64KEY)
        shared_exe.unlink()
        result=native('cleanup',manualPath=str(shared))
        check(not result['historyId'] and not result['items'][0]['canClean']
              and '多个历史安装记录' in result['items'][0]['risk'], 'exact directory collision remains a diagnosis')
    finally:
        shared_exe.unlink(missing_ok=True)
        shared.rmdir()

    app_path_target=run/app_path_name
    check(not exists(app_path_key),'registry fixture does not overwrite a real entry')
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,app_path_key,0,winreg.KEY_WRITE|winreg.KEY_WOW64_64KEY) as record:
        winreg.SetValueEx(record,'',0,winreg.REG_SZ,str(app_path_target))
        winreg.SetValueEx(record,'Path',0,winreg.REG_SZ,str(run))
    backend.openMaintenance(6);backend.scanMaintenance();wait_until(lambda:not backend.busy)
    index=next(i for i,row in enumerate(backend.maintenanceRows) if row['name']==app_path_name)
    broken=backend.maintenanceRows[index]
    check(broken['canRemove'] and broken['target']==str(app_path_target) and
          all(row["kind"] in ("App Paths","应用图标登记","打开方式登记") for row in backend._maintenance_rows),
          'reference workspace detects the missing App Paths executable without mixing in history directories')
    backend.reviewMaintenanceRow(index);check(backend._pending[0]=='remove-reference','App Paths removal requires confirmation')
    backend.cancel();check(exists(app_path_key),'cancel leaves App Paths entry intact')
    app_path_target.write_bytes(b'fixture')
    try:
        native('remove-reference',name=app_path_name,revision=broken['revision'])
    except RuntimeError:
        check(exists(app_path_key),'target reappearing after scan prevents removal')
    else:
        raise AssertionError('restored executable reference should not be removed')
    app_path_target.unlink()
    backend.reviewMaintenanceRow(index);backend.accept()
    wait_until(lambda:not backend.busy and not exists(app_path_key))
    app_path_backup=Path(backend.status.split('已备份：',1)[1])
    check('[HKEY_CURRENT_USER\\'+app_path_key+']' in app_path_backup.read_text(encoding='utf-16'),'backup contains the exact App Paths key')
    restored=subprocess.run([str(Path(os.environ['WINDIR'])/'System32/reg.exe'),'import',str(app_path_backup),'/reg:64'],capture_output=True,timeout=10)
    check(restored.returncode==0 and exists(app_path_key),'App Paths key restored from backup')
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,shell_key,0,winreg.KEY_WRITE) as record:
        winreg.SetValueEx(record,'',0,winreg.REG_SZ,identity)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,shell_key+'\\command',0,winreg.KEY_WRITE) as command:
        winreg.SetValueEx(command,'',0,winreg.REG_SZ,'"'+str(app_path_target)+'"')
    verb=next(row for row in native('shell-review',mode='verbs')['items'] if row['name']==identity)
    check(verb['canRemove'],'missing static current-user menu command can be reviewed')
    message=native('shell-change',mode='verbs',path=verb['path'],revision=verb['revision'])
    check(not exists(shell_key),'only the owned menu command was removed')
    shell_backup=message.split('已备份：',1)[1]
    restored=subprocess.run([str(Path(os.environ['WINDIR'])/'System32/reg.exe'),'import',shell_backup,'/reg:64'],capture_output=True,timeout=10)
    check(restored.returncode==0 and exists(shell_key+'\\command'),'static command restored from backup')
    large=run/'fixture-large.bin'
    large.write_bytes(b'large file test')
    row=next(row for row in scan_space(str(run),Event(),lambda _:None)['files'] if row['path']==str(large))
    native('space-recycle',path=row['path'],bytes=row['bytes'],modified=row['modified'])
    check(not large.exists(),'a verified file can be recycled from the disk listing')
    if absent_drive:
        offline_folder=Path(absent_drive+':\\')/('ClearSweep-E2E-'+identity)
        register(keys[1],'ClearSweep Offline Verification '+identity,offline_folder,'"'+str(offline_folder/'uninstall.exe')+'"')
        offline_app=next(row for row in inventory() if row['key'].casefold()==keys[1].casefold())
        check(any(row['kind']=='注册表' and not row['canClean'] for row in native('cleanup',app=offline_app)['items']),
              'disconnected disk leaves the uninstall registration diagnostic only')
        try:
            native('remove-registry',app=offline_app)
        except RuntimeError:
            check(exists(keys[1]), 'disconnected disk cannot be used as evidence for removing the registration')
        else:
            raise AssertionError('Registration on a disconnected disk was removed')
        winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,keys[1],winreg.KEY_WOW64_64KEY)
    missing=run/'orphan-missing'
    register(keys[1],'ClearSweep Orphan Verification '+identity,missing,'"'+str(missing/'uninstall.exe')+'"')
    orphan=next(item for item in inventory() if item['key'].casefold()==keys[1].casefold())
    backend._set_cleanup_target(orphan);backend._residuals=native('cleanup',app=orphan)['items']
    check(any(c['kind']=='注册表' and c['canClean'] for c in backend._residuals),'owned orphan registration is identified')
    backend.setCategory(0)
    backend.hideCleanupListing();check(backend._pending[0]=='hide-listing', 'hiding is a separate confirmation')
    backend.accept()
    check(exists(keys[1]) and not any(row['id']==orphan['id'] for row in backend.apps), 'hide affects only the ClearSweep listing')
    backend.setCategory(2);backend.select(orphan['id'])
    check(any(row['id']==orphan['id'] for row in backend.apps) and backend.selected['listingHidden'], 'hidden listing can be located')
    backend.showSelectedListing();backend.setCategory(0)
    check(exists(keys[1]) and any(row['id']==orphan['id'] for row in backend.apps), 'show restores listing visibility without changing registration')
    related_keys=[prefix+'ClearSweep.E2E.Group.'+identity+'.'+str(i) for i in range(6)]
    keys.extend(related_keys)
    for i,key in enumerate(related_keys):
        directory=missing if i!=2 else missing.with_name('other-install')
        title=orphan['name'] if i!=3 else orphan['name']+' variation'
        register(key,title,directory,'"'+str(directory/'uninstall.exe')+'"')
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,related_keys[4],0,winreg.KEY_SET_VALUE) as record:
        winreg.SetValueEx(record,'SystemComponent',0,winreg.REG_DWORD,1)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,related_keys[5],0,winreg.KEY_SET_VALUE) as record:
        winreg.SetValueEx(record,'Publisher',0,winreg.REG_SZ,'Another publisher')
    native('change-exclusion',operation='add',kind='registry',value='HKCU\\'+related_keys[1])
    group_scan=native('cleanup',app=orphan)
    related=[row for row in group_scan['items'] if row['relatedRegistry']]
    eligible=[row['registryBackup'] for row in group_scan['items'] if row['registryBackup']]
    check(len(related)==3 and sum(row['registryBackup'] is None for row in related)==2
          and {a['key'].casefold() for a in eligible}=={keys[1].casefold(),related_keys[0].casefold()},
          'group matches exact name, publisher, install folder and uninstaller, with a single shared HKCU view')
    check(all(not row['canClean'] for row in related)
          and any(row['risk']=='命中注册表排除规则' for row in related),
          'related registrations cannot use the remove action and protected entries cannot be exported')
    backend._completed('cleanup',group_scan,'')
    backend.backupRegistryGroup()
    check(backend._pending[0]=='backup-registry-group' and len(backend._pending[1]['paths'])==2,
          'group confirmation binds approved keys and their views')
    backend.cancel()
    check(not any(row['action']=='backup-registry-group' for row in backend._journal.list_entries()[0]),
          'cancelled confirmation does not start a group backup')
    native('change-exclusion',operation='add',kind='registry',value='HKCU\\'+related_keys[0])
    try:
        native('backup-registry',anchor=group_scan['registryAnchor'],
               item=next(item for item in eligible if item["id"]!=orphan["id"]))
    except RuntimeError as error:
        check('排除规则' in str(error), 'backup reloads an exclusion added after approval')
    else:
        raise AssertionError('Group backup ignored a newly added exclusion')
    native('change-exclusion',operation='remove',kind='registry',value='HKCU\\'+related_keys[0])
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,related_keys[0],0,winreg.KEY_SET_VALUE) as record:
        winreg.SetValueEx(record,'DisplayVersion',0,winreg.REG_SZ,'2.0')
    backend.backupRegistryGroup();backend.accept();wait_until(lambda:not backend.busy)
    group_record=next(row for row in backend._journal.list_entries()[0] if row['action']=='backup-registry-group')
    saved_registration=group_record['items'][0]
    check(group_record['state']=='部分完成' and group_record['items'][1]['kind']=='登记备份失败'
          and '已变化' in group_record['items'][1]['error'] and all(exists(key) for key in related_keys+[keys[1]]),
          'backup keeps a successful receipt when a later snapshot is stale and preserves all registry keys')
    check(saved_registration['path'].casefold()==('HKEY_CURRENT_USER\\'+keys[1]).casefold()
          and saved_registration['view']=='Registry64'
          and native('recovery-status',items=[dict(saved_registration,backupOnly=True)])==['registry-original-present'],
          'backup recovery verifies the original view, checksum and existing registration')
    check(any(line.casefold()==('['+saved_registration['path']+']').casefold()
              for line in Path(saved_registration['backup']).read_text(encoding='utf-16').splitlines()),
          'the group export contains the approved registry key')
    group_scan=native('cleanup',app=orphan)
    related_item=next(row['registryBackup'] for row in group_scan['items']
                      if row['relatedRegistry'] and row['registryBackup'])
    winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,related_keys[0],winreg.KEY_WOW64_64KEY)
    try:
        native('backup-registry',anchor=group_scan['registryAnchor'],item=related_item)
    except RuntimeError as error:
        check('不存在' in str(error) and not exists(related_keys[0]),'a removed registration cannot be exported')
    else:
        raise AssertionError('Group backup exported a missing registration')
    native('change-exclusion',operation='remove',kind='registry',value='HKCU\\'+related_keys[1])
    stop=Event()
    stopped_record=backend._journal.start('backup-registry-group',{'paths':[row['path'] for row in group_scan['items']
                                                                         if row['registryBackup']]},orphan,'')
    backend._journal.backup_registrations(stopped_record,group_scan['registryAnchor'],
        [group_scan['registryAnchor'],related_item],native,stop,lambda *_:stop.set())
    stopped=next(row for row in backend._journal.list_entries()[0] if row['id']==stopped_record['id'])
    check(stopped['state']=='部分完成' and len(stopped['items'])==1 and '未处理' in stopped['message'],
          'stopping between entries keeps the first receipt and skips the next entry')
    backend._completed('cleanup',native('cleanup',app=orphan),'')
    backend.removeRegistry();check(backend._pending[0]=='remove-registry','registry removal requires its own confirmation')
    backend.cancel();check(exists(keys[1]),'cancel preserves orphan registration')
    backend.removeRegistry();backend.accept();wait_until(lambda:not backend.busy and not exists(keys[1]))
    check(not any(row['id']==orphan['id'] for row in backend.apps), 'verified registry removal updates the listing immediately')
    backup=Path(backend.status.split('已备份：',1)[1]);content=backup.read_text(encoding='utf-16')
    registry_item = next(row for row in backend._journal.list_entries()[0] if row['action']=='remove-registry')['items'][0]
    check(registry_item['view']=='Registry64' and registry_item['backup']==str(backup)
          and registry_item['path'].casefold()==('HKEY_CURRENT_USER\\'+keys[1]).casefold(),
          'registry receipt preserves the exact origin and view')
    altered = dict(registry_item, digest='0'*64)
    foreign = dict(registry_item, account='S-1-5-18')
    old = dict(kind='注册表备份', backup=str(backup))
    missing_registry = dict(registry_item, backup=str(backup.with_name(uuid.uuid4().hex + '.reg')))
    check(native('recovery-status', items=[registry_item, altered, foreign, old, missing_registry])
          == ['registry-clear', 'modified', 'other-account', 'registry-unlinked', 'missing'],
          'registry review distinguishes matching, changed, other-account, old and missing backups')
    headers=[line for line in content.splitlines() if line.startswith('[')]
    expected='['+'HKEY_CURRENT_USER'+chr(92)+keys[1]+']'
    check(len(headers)==1 and headers[0].casefold()==expected.casefold(),'backup is restricted to the owned registry record')
    imported=subprocess.run([str(Path(os.environ['WINDIR'])/'System32/reg.exe'),'import',str(backup),'/reg:64'],capture_output=True,timeout=10)
    check(imported.returncode==0 and exists(keys[1]),'exported registry backup can be restored')
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,keys[1]) as record:check(winreg.QueryValueEx(record,'DisplayName')[0]==orphan['name'],'restored registration preserves metadata')
    check(native('recovery-status', items=[registry_item])==['registry-conflict'],
          'restored registry key is detected as occupied in the recorded view')
    receipt32 = native('remove-registry', app=dict(orphan, view='Registry32'), receipt=True)
    backup32 = Path(receipt32['backup'])
    check(receipt32['view']=='Registry32' and not exists(keys[1]) and
          native('recovery-status', items=[dict(receipt32, kind='注册表备份')])==['registry-clear'],
          '32-bit registry export and view review are preserved separately')
    imported32=subprocess.run([str(Path(os.environ['WINDIR'])/'System32/reg.exe'),'import',str(backup32),'/reg:32'],capture_output=True,timeout=10)
    check(imported32.returncode==0 and exists(keys[1]), 'owned registration restores through its recorded 32-bit view')

    check(startup_value() is None,'startup verification uses an unused name')
    set_startup(winreg.REG_EXPAND_SZ)
    item=next(row for row in native('startup')['items'] if row['name']==startup_name)
    set_startup(winreg.REG_SZ)
    try:
        native('disable',item=item)
    except RuntimeError:
        check(startup_value()==(startup_command,winreg.REG_SZ),'stale startup selection cannot change value type')
    else:
        raise AssertionError('changed startup value should remain untouched')
    set_startup(winreg.REG_EXPAND_SZ)
    backend.navigate(2);wait_until(lambda:not backend.busy)
    backend.selectStartup(next(i for i,row in enumerate(backend.startups) if row['name']==startup_name and not row['disabled']))
    backend.changeStartup();backend.accept();wait_until(lambda:not backend.busy and startup_value() is None)
    check(startup_value() is None,'startup registry value moves into backup')
    startup_history = next(row for row in backend._journal.list_entries()[0] if row['action']=='disable')
    startup_attachment = startup_history['items'][0]
    set_startup(winreg.REG_SZ)
    duplicate = next(row for row in native('startup')['items'] if row['name']==startup_name and not row['disabled'])
    second_receipt = native('disable',item=duplicate,receipt=True)
    check(startup_attachment['backup']!=second_receipt['record'] and
          native('recovery-status', items=[startup_attachment, dict(startup_attachment, backup='')])==['present', 'startup-unlinked'],
          'startup receipt distinguishes two same-name backups and old unlinked history')
    backend.navigate(5);backend.selectHistory(startup_history['id']);backend.openRecoveryItem(0)
    wait_until(lambda:not backend.busy)
    disabled = backend.startupSelected
    check(backend.page==2 and disabled['disabled'] and disabled['record']==startup_attachment['backup'],
          'recovery center selects the exact startup backup among same-name records')
    backend.changeStartup();backend.accept();wait_until(lambda:not backend.busy and startup_value() is not None)
    check(startup_value()==(startup_command,winreg.REG_EXPAND_SZ),'restore preserves raw startup command and registry value type')
    check(native('recovery-status', items=[startup_attachment])==['missing'], 'restored startup backup is marked consumed')
    second = next(row for row in backend.startups if row['record']==second_receipt['record'])
    backend.navigate(5);backend.selectHistory(startup_history['id']);backend.openRecoveryItem(0)
    wait_until(lambda:not backend.busy)
    check(backend.startupIndex < 0, 'missing startup backup never selects the remaining same-name record')
    try:
        native('restore',item=second)
    except RuntimeError as error:
        check('同名' in str(error) and Path(second['record']).is_file(), 'same-name startup conflict preserves the other backup')
    else:
        raise AssertionError('An occupied startup value must block restore')
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,startup_key,0,winreg.KEY_WRITE|winreg.KEY_WOW64_64KEY) as record:
        winreg.DeleteValue(record,startup_name)
    second = next(row for row in native('startup')['items'] if row['record']==second_receipt['record'])
    native('restore',item=second)
    report=dict(checks=checks,passed=len(checks),ownedFixtureOnly=True,fixtureDirectory=str(run),registryBackup=str(backup),userSoftwareModified=False)
    (run/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=True))
finally:
    for operation in backend._journal.list_entries()[0]:
        if operation["action"] != "backup-registry-group":
            continue
        for item in operation["items"]:
            if item["kind"] != "注册表备份":
                continue
            registry_file=Path(item["backup"])
            if (registry_file.parent == backup_root.parent / "Backups"
                    and not any(p.is_symlink() or p.is_junction() for p in (registry_file, registry_file.parent))
                    and registry_file.is_file() and identity in registry_file.read_text(encoding='utf-16')):
                registry_file.unlink()
    if file_backup is not None:
        payload = file_backup / 'files'
        meta = file_backup / 'snapshot.json'
        if (not any(p.is_symlink() or p.is_junction() for p in (backup_root, file_backup.parent, file_backup, payload))
                and meta.is_file() and not meta.is_symlink() and json.loads(meta.read_text(encoding='utf-8'))['path'] == str(install)
                and {p.name for p in payload.iterdir()} == {'fixture-data.txt'}):
            (payload/'fixture-data.txt').unlink()
            payload.rmdir()
            meta.unlink()
            file_backup.rmdir()
            file_backup.parent.rmdir()
    if startup_value() is not None:
        assert startup_value()[0]==startup_command
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,startup_key,0,winreg.KEY_WRITE|winreg.KEY_WOW64_64KEY) as record:
            winreg.DeleteValue(record,startup_name)
    if exists(shell_key):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,shell_key) as record:assert winreg.QueryValueEx(record,'')[0]==identity
        if exists(shell_key+'\\command'):
            winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,shell_key+'\\command',winreg.KEY_WOW64_64KEY)
        winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,shell_key,winreg.KEY_WOW64_64KEY)
    if exists(app_path_key):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,app_path_key) as record:
            assert winreg.QueryValueEx(record,'Path')[0]==str(run)
        winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,app_path_key,winreg.KEY_WOW64_64KEY)
    for key in keys+keyword_keys:
        if exists(key):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key) as record:assert winreg.QueryValueEx(record,'ClearSweepFixture')[0]==identity
            winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER,key,winreg.KEY_WOW64_64KEY)
    if install.is_dir() and {p.name for p in install.iterdir()}=={'fixture-data.txt'}:
        (install/'fixture-data.txt').unlink()
        install.rmdir()
