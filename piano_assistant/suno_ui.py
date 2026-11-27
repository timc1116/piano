"""Honest connection status and independent local audio intake inside piano."""
import tkinter as tk
from tkinter import ttk, filedialog, simpledialog, messagebox
from pathlib import Path
from . import suno_local
from .playback import WindowsPlayer


# Open workspace.
def open_workspace(host):
    # Use toplevel on tk to compute window.
    window=tk.Toplevel(host.root); window.title('Suno · 接入核查与本地成品'); window.geometry('900x400')
    # Use path to compute folder.
    folder=Path(str(host.session.path)+'.suno')
    state={'path':None,'player':None}
    # Pack.
    ttk.Label(window,text=suno_local.BLOCKER,wraplength=850).pack(fill='x',padx=15,pady=15)
    # Pack.
    ttk.Label(window,text='官方 Platform: '+suno_local.PLATFORM_URL+'\n官方 MCP: '+suno_local.MCP_URL,
              wraplength=850).pack(fill='x',padx=15)
    # Pack.
    ttk.Label(window,text='下方仅接收你已有权使用的本地成品。原琴不会被自动拼入；没有分轨、MIDI 或乐谱。\n只支持 16-bit PCM WAV；来源说明是用户声明，尚未由接口核验。',wraplength=850).pack(fill='x',padx=15,pady=15)
    # Use string var on tk to compute status.
    status=tk.StringVar(window,value='未选择音频成品；没有远端生成任务。')
    # Pack.
    ttk.Label(window,textvariable=status,wraplength=850).pack(fill='x',padx=15)
    # Stop.
    def stop():
        # Handle the case where state['player'].
        if state['player']: state['player'].stop()
    # Select.
    def select(path):
        # Use load on suno local to compute value.
        value=suno_local.load(path)
        # Stop.
        stop(); state['path']=path
        # Set on status.
        status.set(f"当前：{value['label']} / {value['output_id']}；仅音频，未标为最终成品。")
    def intake():
        # Use askopenfilename on filedialog to compute path.
        path=filedialog.askopenfilename(parent=window,filetypes=[('本地 PCM WAV','*.wav')])
        # Exit early when no path.
        if not path:return
        # Use askstring on simpledialog to compute label.
        label=simpledialog.askstring('名称','成品名称',parent=window)
        # Exit early when no label.
        if not label:return
        # Use askstring on simpledialog to compute reference.
        reference=simpledialog.askstring('来源','请填写作品 ID 或来源说明（不填密钥、Cookie 或私密下载链接）',parent=window)
        # Exit early when no reference.
        if not reference:return
        # Select.
        select(suno_local.register(path,folder,label,reference))
    def reopen():
        # Use askopenfilename on filedialog to compute path.
        path=filedialog.askopenfilename(parent=window,filetypes=[('独立音频成品','*.audio-output.json')])
        # Handle the case where path.
        if path:select(path)
    # Play.
    def play():
        # Handle a missing state['path'].
        if state['path'] is None:raise ValueError('请先选择本地成品')
        # Use load on suno local to compute value.
        value=suno_local.load(state['path'])
        # Stop on host.
        host.stop(); stop()
        # Use getattr to compute previous.
        previous=getattr(host,'_independent_output_stop',None)
        # Handle the case where previous.
        if previous:previous()
        host._independent_output_stop=stop
        # Handle a missing state['player'].
        if state['player'] is None:state['player']=WindowsPlayer()
        # Play recording on state['player'].
        state['player'].play_recording(value['audio']['path'],0,value['audio']['duration'])
        # Set on status.
        status.set('正在播放所选独立音频：'+value['label']+'；未听审，不代表 MIDI / 乐谱准确。')
    def guard(action):
        # Run.
        def run():
            try:action()
            except Exception as exc:messagebox.showerror('Suno 本地成品',str(exc),parent=window)
        return run
    # Use frame on ttk to compute bar.
    bar=ttk.Frame(window);bar.pack(pady=20)
    # Process each label, action.
    for label,action in [('登记本地成品',intake),('选择 / 重开',reopen),('试听选中音频',play),('停止',stop)]:
        # Pack.
        ttk.Button(bar,text=label,command=guard(action)).pack(side='left')
    def destroyed(event):
        # Handle the case where event.widget is window.
        if event.widget is window:
            # After cancel on window.
            window.after_cancel(state['timer'])
            # Handle the case where state['player'].
            if state['player']:state['player'].close()
    def poll():
        try:
            # Handle the case where state['player'].
            if state['player']:state['player'].status()
        except Exception as exc:
            # Stop.
            stop(); status.set('试听失败：'+str(exc))
        # Use after on window to compute state['timer'].
        state['timer']=window.after(200,poll)
    # Use after on window to compute state['timer'].
    state['timer']=window.after(200,poll)
    # Bind on window.
    window.bind('<Destroy>',destroyed)
    return window
