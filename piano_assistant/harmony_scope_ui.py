"""Local-only, explicit phrase and motif protection review."""
import copy
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from . import project_store as store
from .climax_midi import atomic_create, canonical
from .harmony_preservation import prepare, prepare_auto


# Open scope.
def open_scope(host):
    if not host.resolve_draft('钢琴和声保护'): return
    # Use deepcopy on copy to compute snapshot.
    snapshot=copy.deepcopy(host.session.piece)
    revision=host.session.revision
    # Keep connection on store scoped to this block.
    with store._connection(host.session.path) as db:
        # Use load on store to compute state, assets, versions, .
        state,assets,versions,_=store._load(db)
        midi=versions[snapshot['version_id']]['midi']
    # Use toplevel on tk to compute window.
    window=tk.Toplevel(host.root);window.title('钢琴和声改善 · 完整乐句保护');window.geometry('1050x750')
    # Pack.
    ttk.Label(window,text='可授权程序自动分析全曲，或手工指定乐句与保护音。Suno 尚未接通。\n自动身份为规则推断，不确定音符保留；所有模式保留时序、力度、音数与踏板。').pack(fill='x')
    # Use frame on ttk to compute bar.
    bar=ttk.Frame(window);bar.pack(fill='x')
    # Use string var on tk to compute start.
    start=tk.StringVar(window,value=host.start.get());end=tk.StringVar(window,value=host.end.get())
    for label,var in [('乐句开始（秒）',start),('乐句结束（秒）',end)]:
        # Pack.
        ttk.Label(bar,text=label).pack(side='left');ttk.Entry(bar,textvariable=var,width=12).pack(side='left')
    # Use boolean var on tk to compute confirmed.
    confirmed=tk.BooleanVar(window,value=False)
    # Pack.
    ttk.Checkbutton(window,text='我已试听并确认这是完整乐句（不按固定时长切分）',variable=confirmed).pack(anchor='w')
    # Use treeview on ttk to compute table.
    table=ttk.Treeview(window,columns=('pitch','start','end','policy'),show='tree headings',selectmode='extended')
    # Heading on table.
    table.heading('#0',text='音符 ID')
    # Process each col, label.
    for col,label in [('pitch','音高'),('start','起点秒'),('end','结束秒'),('policy','保护/修改')]:table.heading(col,text=label)
    # Column on table.
    table.column('#0',width=180);table.column('policy',width=230)
    # Use scrollbar on ttk to compute scroll.
    scroll=ttk.Scrollbar(window,command=table.yview);table.configure(yscrollcommand=scroll.set)
    # Pack on scroll.
    scroll.pack(side='right',fill='y');table.pack(fill='both',expand=True)
    # Index the selected entries as policies.
    policies={n['id']:'保留' for n in snapshot['notes']}
    # Index the selected entries as notes.
    notes={n['id']:n for n in snapshot['notes']}
    # Process n from snapshot['notes'].
    for n in snapshot['notes']:
        # Insert on table.
        table.insert('', 'end',iid=n['id'],text=n['id'],values=(n['pitch'],n['start'],n['end'],'保留'))
    # Use frame on ttk to compute navigation.
    navigation=ttk.Frame(window);navigation.pack(fill='x')
    # Open candidates.
    def open_candidates():
        from .harmony_workspace_ui import open_workspace
        # Open workspace.
        open_workspace(host)
    def automatic():
        # Keep connection on store scoped to this block.
        with store._connection(host.session.path) as db:
            # Use load on store to compute current, , , .
            current,_,_,_=store._load(db)
        # Reject this input when current[2] != revision or host.session.piece != snapshot.
        if current[2]!=revision or host.session.piece!=snapshot:
            raise ValueError('主工程已变化，请重新打开保护配置')
        # Use prepare auto to compute request.
        request=prepare_auto(snapshot,midi,authorized=True)
        # Divide to calculate path.
        path=Path(str(host.session.path)+'.harmony')/(request['request_id']+'.request.json')
        # Atomic create.
        atomic_create(path,canonical(request))
        from .harmony_workspace_ui import open_workspace
        # Open workspace.
        open_workspace(host,request)
        # Set on status.
        status.set('已保存全曲自动分析请求；身份为推断，未记录人工确认：'+str(path))
    # Pack.
    ttk.Button(navigation,text='授权程序自动判断全曲保护 / 伴奏',command=host.action(automatic)).pack(side='left')
    # Pack.
    ttk.Button(navigation,text='打开独立和声候选工作区',command=host.action(open_candidates)).pack(side='left')
    # Open suno.
    def open_suno():
        from .suno_ui import open_workspace
        # Open workspace.
        open_workspace(host)
    # Pack.
    ttk.Button(navigation,text='Suno 接入 / 本地成品',command=host.action(open_suno)).pack(side='left')
    # Use frame on ttk to compute actions.
    actions=ttk.Frame(window);actions.pack(fill='x')
    def mark(policy):
        # Process ident from table.selection().
        for ident in table.selection():
            policies[ident]=policy;n=notes[ident]
            # Item on table.
            table.item(ident,values=(n['pitch'],n['start'],n['end'],policy))
    for label in ('保护动机/旋律','允许伴奏改音高','保留'):
        # Pack.
        ttk.Button(actions,text=label,command=lambda p=label:mark(p)).pack(side='left')
    # Use string var on tk to compute status.
    status=tk.StringVar(window,value='未保存；请先在主窗口同音色试听完整乐句，再明确标记。')
    # Pack.
    ttk.Label(window,textvariable=status,wraplength=1000).pack(fill='x')
    # Save.
    def save():
        # Keep connection on store scoped to this block.
        with store._connection(host.session.path) as db:
            # Use load on store to compute current, , , .
            current,_,_,_=store._load(db)
        # Reject this input when current[2] != revision or host.session.piece != snapshot.
        if current[2]!=revision or host.session.piece!=snapshot:
            raise ValueError('主工程已变化，请重新打开保护配置')
        # Use prepare to compute request.
        request=prepare(snapshot,midi,float(start.get()),float(end.get()),
            [i for i,p in policies.items() if p=='允许伴奏改音高'],
            [i for i,p in policies.items() if p=='保护动机/旋律'],confirmed.get())
        # Divide to calculate path.
        path=Path(str(host.session.path)+'.harmony')/(request['request_id']+'.request.json')
        # Atomic create.
        atomic_create(path,canonical(request))
        # Set on status.
        status.set('仅已保存本地保护请求，未生成：'+str(path))
    # Pack.
    ttk.Button(actions,text='确认并保存保护请求（不生成）',command=host.action(save)).pack(side='left')
    # Pack.
    ttk.Button(actions,text='取消',command=window.destroy).pack(side='left')
