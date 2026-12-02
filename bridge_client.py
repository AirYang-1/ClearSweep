"""Small JSON client shared by background operations and native file dialogs."""
from pathlib import Path
import json,subprocess,sys

BASE=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
LABELS={'inventory':'读取应用清单','startup':'读取启动项','cleanup':'扫描关联残留','uninstall':'启动或等待卸载程序','recycle':'移入回收站','remove-registry':'备份并移除孤立登记','disable':'禁用启动项','restore':'恢复启动项','cache-scan':'扫描应用缓存','cache-recycle':'缓存移入回收站'}
LABELS.update({'maintenance':'扫描历史目录和失效引用','remove-reference':'备份并移除失效引用'})
LABELS['space-recycle']='回收所选大文件'
LABELS.update({'shell-review':'检查外壳登记','shell-change':'备份并移除外壳登记','restore-files':'从备份恢复目录'})
LABELS['recovery-status']='核验恢复条目状态'
LABELS['rescue']='按路径定位卸载登记'
RECOVERY_STATES = {'', 'unknown', 'offline', 'present', 'missing', 'incomplete', 'conflict', 'blocked',
                   'registry-unlinked', 'registry-clear', 'registry-conflict', 'startup-unlinked',
                   'other-account', 'modified'}

def invoke(action,**payload):
    label=LABELS.get(action,'执行操作')
    try:
        timeout = None if action in ('uninstall', 'restore-files') or payload.get('fileBatch') else 180
        if action == 'recovery-status':
            timeout = 8
        if action == 'rescue':
            timeout = 25
        process=subprocess.run([str(BASE/'ClearSweep.Engine.exe')],input=json.dumps(dict(action=action,**payload),ensure_ascii=False),capture_output=True,text=True,encoding='utf-8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW,timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(label+'超时。请稍后重试；本次未自动重试。') from error
    except OSError as error:
        raise RuntimeError(label+'失败，无法启动 Windows 操作引擎。\n\n'+str(error)) from error
    try:
        result=json.loads(process.stdout.lstrip('\ufeff').rsplit('\nCLEARSWEEP_RESULT:',1)[-1])
    except (ValueError,TypeError) as error:
        detail=process.stderr.strip()[-2000:]
        raise RuntimeError(label+f'失败，操作引擎未返回有效结果（退出代码 0x{process.returncode & 0xffffffff:08X}）。'+('\n\n'+detail if detail else '')) from error
    if not isinstance(result,dict) or type(result.get('ok')) is not bool:
        raise RuntimeError(label+'失败，操作引擎返回了不支持的数据。')
    if not result['ok']:raise RuntimeError(str(result.get('error') or label+'未完成。'))
    if process.returncode or 'data' not in result:
        raise RuntimeError(label+f'失败，操作引擎结果不完整（退出代码 0x{process.returncode & 0xffffffff:08X}）。')
    data=result['data']
    if action == 'rescue' and (not isinstance(data, dict) or type(data.get('complete')) is not bool
            or not all(isinstance(data.get(key), str) for key in ('input', 'target', 'kind', 'signature'))
            or not isinstance(data.get('items'), list) or not all(
                isinstance(item, dict) and isinstance(item.get('app'), dict) and isinstance(item['app'].get('id'), str)
                and isinstance(item.get('evidence'), list) and all(isinstance(reason, str) for reason in item['evidence'])
                and type(item.get('canReview')) is bool and type(item.get('canUninstall')) is bool for item in data['items'])):
        raise RuntimeError(label+'失败，定位结果不完整。')
    if action == 'recovery-status' and (not isinstance(data, list) or len(data) != len(payload['items'])
            or not all(isinstance(state, str) and state in RECOVERY_STATES for state in data)):
        raise RuntimeError(label+'失败，状态结果不完整。')
    collection='apps' if action=='inventory' else 'items' if action in ('startup','cleanup','cache-scan','maintenance','shell-review') else None
    if collection and (not isinstance(data,dict) or not isinstance(data.get(collection),list) or not all(isinstance(item,dict) for item in data[collection])):
        raise RuntimeError(label+'失败，清单数据不完整。请刷新重试。')
    if action=='uninstall' and (not isinstance(data,dict) or type(data.get('exitCode')) is not int or type(data.get('canReview')) is not bool):
        raise RuntimeError(label+'失败，未能确认卸载结果；未启动残留清理。')
    if action == 'recycle' and payload.get('receipts'):
        if not isinstance(data,dict) or not isinstance(data.get('items'),list) or not isinstance(data.get('error'),str) or not isinstance(data.get('message'),str) or not all(
            isinstance(item,dict) and all(isinstance(item.get(key),str) for key in ('path','recycledPath')) for item in data['items']):
            raise RuntimeError(label+'失败，回收操作结果不完整。请在回收站核对。')
        if payload.get('fileBatch') and (not isinstance(data.get('backups'), list) or not all(
            isinstance(item, dict) and all(isinstance(item.get(key), str) for key in ('path', 'backupId')) for item in data['backups'])):
            raise RuntimeError('引擎未返回完整的独立备份记录，请到恢复中心核对。')
    elif action in ('remove-registry', 'disable') and payload.get('receipt'):
        fields = ('message', 'backup', 'path', 'view', 'account', 'digest') if action == 'remove-registry' else ('message', 'record')
        if not isinstance(data, dict) or not all(isinstance(data.get(field), str) and data[field] for field in fields):
            raise RuntimeError(label+'未返回完整的备份记录。请到备份目录核对。')
    elif action in ('recycle','remove-registry','disable','restore','cache-recycle','remove-reference','space-recycle','shell-change','restore-files') and not isinstance(data,str):
        raise RuntimeError(label+'失败，操作结果不完整。')
    return data
