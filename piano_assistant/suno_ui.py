"""Honest connection status and independent local audio intake inside piano."""
import tkinter as tk
from tkinter import ttk, filedialog, simpledialog, messagebox
from pathlib import Path
from . import suno_local
from .playback import WindowsPlayer


def open_workspace(host):
    window=tk.Toplevel(host.root); window.title('Suno · 接入核查与本地成品'); window.geometry('900x400')
    folder=Path(str(host.session.path)+'.suno')
    state={'path':None,'player':None}
    ttk.Label(window,text=suno_local.BLOCKER,wraplength=850).pack(fill='x',padx=15,pady=15)
    ttk.Label(window,text='官方 Platform: '+suno_local.PLATFORM_URL+'\n官方 MCP: '+suno_local.MCP_URL,
              wraplength=850).pack(fill='x',padx=15)
    ttk.Label(window,text='下方仅接收你已有权使用的本地成品。原琴不会被自动拼入；没有分轨、MIDI 或乐谱。\n只支持 16-bit PCM WAV；来源说明是用户声明，尚未由接口核验。',wraplength=850).pack(fill='x',padx=15,pady=15)
    status=tk.StringVar(window,value='未选择音频成品；没有远端生成任务。')
    ttk.Label(window,textvariable=status,wraplength=850).pack(fill='x',padx=15)
    def stop():
        if state['player']: state['player'].stop()
    def select(path):
        value=suno_local.load(path)
        stop(); state['path']=path
        status.set(f"当前：{value['label']} / {value['output_id']}；仅音频，未标为最终成品。")
    def intake():
        path=filedialog.askopenfilename(parent=window,filetypes=[('本地 PCM WAV','*.wav')])
        if not path:return
        label=simpledialog.askstring('名称','成品名称',parent=window)
        if not label:return
        reference=simpledialog.askstring('来源','请填写作品 ID 或来源说明（不填密钥、Cookie 或私密下载链接）',parent=window)
        if not reference:return
        select(suno_local.register(path,folder,label,reference))
    def reopen():
        path=filedialog.askopenfilename(parent=window,filetypes=[('独立音频成品','*.audio-output.json')])
        if path:select(path)
    def play():
        if state['path'] is None:raise ValueError('请先选择本地成品')
        value=suno_local.load(state['path'])
        host.stop(); stop()
        previous=getattr(host,'_independent_output_stop',None)
        if previous:previous()
        host._independent_output_stop=stop
        if state['player'] is None:state['player']=WindowsPlayer()
        state['player'].play_recording(value['audio']['path'],0,value['audio']['duration'])
        status.set('正在播放所选独立音频：'+value['label']+'；未听审，不代表 MIDI / 乐谱准确。')
    def guard(action):
        def run():
            try:action()
            except Exception as exc:messagebox.showerror('Suno 本地成品',str(exc),parent=window)
        return run
    bar=ttk.Frame(window);bar.pack(pady=20)
    for label,action in [('登记本地成品',intake),('选择 / 重开',reopen),('试听选中音频',play),('停止',stop)]:
        ttk.Button(bar,text=label,command=guard(action)).pack(side='left')
    def destroyed(event):
        if event.widget is window:
            window.after_cancel(state['timer'])
            if state['player']:state['player'].close()
    def poll():
        try:
            if state['player']:state['player'].status()
        except Exception as exc:
            stop(); status.set('试听失败：'+str(exc))
        state['timer']=window.after(200,poll)
    state['timer']=window.after(200,poll)
    window.bind('<Destroy>',destroyed)
    return window
