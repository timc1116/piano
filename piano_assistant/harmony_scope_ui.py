"""Local-only, explicit phrase and motif protection review."""
import copy
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from . import project_store as store
from .climax_midi import atomic_create, canonical
from .harmony_preservation import prepare, prepare_auto


def open_scope(host):
    if not host.resolve_draft('钢琴和声保护'): return
    snapshot=copy.deepcopy(host.session.piece)
    revision=host.session.revision
    with store._connection(host.session.path) as db:
        state,assets,versions,_=store._load(db)
        midi=versions[snapshot['version_id']]['midi']
    window=tk.Toplevel(host.root);window.title('钢琴和声改善 · 完整乐句保护');window.geometry('1050x750')
    ttk.Label(window,text='可授权程序自动分析全曲，或手工指定乐句与保护音。Suno 尚未接通。\n自动身份为规则推断，不确定音符保留；所有模式保留时序、力度、音数与踏板。').pack(fill='x')
    bar=ttk.Frame(window);bar.pack(fill='x')
    start=tk.StringVar(window,value=host.start.get());end=tk.StringVar(window,value=host.end.get())
    for label,var in [('乐句开始（秒）',start),('乐句结束（秒）',end)]:
        ttk.Label(bar,text=label).pack(side='left');ttk.Entry(bar,textvariable=var,width=12).pack(side='left')
    confirmed=tk.BooleanVar(window,value=False)
    ttk.Checkbutton(window,text='我已试听并确认这是完整乐句（不按固定时长切分）',variable=confirmed).pack(anchor='w')
    table=ttk.Treeview(window,columns=('pitch','start','end','policy'),show='tree headings',selectmode='extended')
    table.heading('#0',text='音符 ID')
    for col,label in [('pitch','音高'),('start','起点秒'),('end','结束秒'),('policy','保护/修改')]:table.heading(col,text=label)
    table.column('#0',width=180);table.column('policy',width=230)
    scroll=ttk.Scrollbar(window,command=table.yview);table.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y');table.pack(fill='both',expand=True)
    policies={n['id']:'保留' for n in snapshot['notes']}
    notes={n['id']:n for n in snapshot['notes']}
    for n in snapshot['notes']:
        table.insert('', 'end',iid=n['id'],text=n['id'],values=(n['pitch'],n['start'],n['end'],'保留'))
    navigation=ttk.Frame(window);navigation.pack(fill='x')
    def open_candidates():
        from .harmony_workspace_ui import open_workspace
        open_workspace(host)
    def automatic():
        with store._connection(host.session.path) as db:
            current,_,_,_=store._load(db)
        if current[2]!=revision or host.session.piece!=snapshot:
            raise ValueError('主工程已变化，请重新打开保护配置')
        request=prepare_auto(snapshot,midi,authorized=True)
        path=Path(str(host.session.path)+'.harmony')/(request['request_id']+'.request.json')
        atomic_create(path,canonical(request))
        from .harmony_workspace_ui import open_workspace
        open_workspace(host,request)
        status.set('已保存全曲自动分析请求；身份为推断，未记录人工确认：'+str(path))
    ttk.Button(navigation,text='授权程序自动判断全曲保护 / 伴奏',command=host.action(automatic)).pack(side='left')
    ttk.Button(navigation,text='打开独立和声候选工作区',command=host.action(open_candidates)).pack(side='left')
    def open_suno():
        from .suno_ui import open_workspace
        open_workspace(host)
    ttk.Button(navigation,text='Suno 接入 / 本地成品',command=host.action(open_suno)).pack(side='left')
    actions=ttk.Frame(window);actions.pack(fill='x')
    def mark(policy):
        for ident in table.selection():
            policies[ident]=policy;n=notes[ident]
            table.item(ident,values=(n['pitch'],n['start'],n['end'],policy))
    for label in ('保护动机/旋律','允许伴奏改音高','保留'):
        ttk.Button(actions,text=label,command=lambda p=label:mark(p)).pack(side='left')
    status=tk.StringVar(window,value='未保存；请先在主窗口同音色试听完整乐句，再明确标记。')
    ttk.Label(window,textvariable=status,wraplength=1000).pack(fill='x')
    def save():
        with store._connection(host.session.path) as db:
            current,_,_,_=store._load(db)
        if current[2]!=revision or host.session.piece!=snapshot:
            raise ValueError('主工程已变化，请重新打开保护配置')
        request=prepare(snapshot,midi,float(start.get()),float(end.get()),
            [i for i,p in policies.items() if p=='允许伴奏改音高'],
            [i for i,p in policies.items() if p=='保护动机/旋律'],confirmed.get())
        path=Path(str(host.session.path)+'.harmony')/(request['request_id']+'.request.json')
        atomic_create(path,canonical(request))
        status.set('仅已保存本地保护请求，未生成：'+str(path))
    ttk.Button(actions,text='确认并保存保护请求（不生成）',command=host.action(save)).pack(side='left')
    ttk.Button(actions,text='取消',command=window.destroy).pack(side='left')
