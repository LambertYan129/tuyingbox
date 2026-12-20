import {useEffect, useRef, useState} from 'react'
import {Captions, FolderOpen, ImagePlay, RefreshCw, X} from 'lucide-react'
import './SubtitlePanel.css'

type Track = {index?:number; path?:string; label:string; lang:string; codec:string; default?:boolean; forced?:boolean; match:string; offset?:number|string}
type Result = {tracks:Track[]; fonts:string[]; duration:number; warnings:string[]}
type Rule = {language?:string; source?:string; keyword?:string}
type Props = {
  paths:string[]; current?:string; options:Record<string,any>
  patch:(v:Record<string,any>)=>void; notify:(text:string,failure?:boolean)=>void
  api:(name:string,data?:any)=>Promise<any>
}
const actions: Record<string,string> = {
  burn:'单轨压制',dual:'双轨同屏',separate:'分轨压制',soft:'软字幕封装',extract:'提取字幕'
}
const languages: Record<string,string> = {zh:'中文',chs:'简体中文',cht:'繁体中文',ja:'日语',en:'英语',ko:'韩语'}
const key = (t:Track)=>JSON.stringify([t.path,t.index])
const file = (p:string)=>p.split(/[\\/]/).pop()
const blank:Result={tracks:[],fonts:[],duration:0,warnings:[]}
const matchText: Record<string,string> = {exact:'同名',name:'文件名匹配',episode:'集数匹配',manual:'手动导入'}
const enough = (n:number,action:string)=>action==='dual'?n===2:action==='burn'?n===1:n>0

function recommend(tracks:Track[],rule:Rule,action:string) {
  if (action==='dual') return []
  const candidates=tracks.filter(t=>{
    const lang=rule.language
    if (lang && t.lang!==lang && !(lang==='zh' && ['chs','cht'].includes(t.lang))) return false
    if (rule.keyword && !(t.label+' '+t.codec).toLowerCase().includes(rule.keyword.toLowerCase().trim())) return false
    if (rule.source==='inside' && t.path || rule.source==='outside' && !t.path) return false
    return t.match!=='manual'
  })
  // Only pick unambiguous matches. Prefer a matching file to unrelated episode numbers.
  const level = (t:Track) => ({exact:1,name:2,embedded:3,episode:4}[t.match] || 9)
  const best = Math.min(...candidates.map(level))
  const bestTracks=candidates.filter(t=>level(t)===best)
  return bestTracks.length===1?bestTracks:[]
}

export default function SubtitlePanel({api,paths,current,options:o,patch,notify}:Props) {
  const [catalog,store]=useState<Record<string,Result>>({})
  const [loading,busy]=useState(false)
  const [version,reload]=useState(0)
  const [pinned,pin]=useState('')
  const [at,time]=useState('1')
  const [preview,show]=useState('')
  const [pending,wait]=useState(false)
  const [failure,error]=useState('')
  const [manual,setManual]=useState<Record<string,string[]>>(()=>{
    const restored:Record<string,string[]>={}
    for(const p of paths){
      const extra=(o.subMap?.[p] || []).filter((t:Track)=>t.path).map((t:Track)=>t.path!)
      if(extra.length)restored[p]=extra
    }
    return restored
  })
  const action:string=o.subAction||'burn'
  const rule:Rule=o.subRule||{}
  const map:Record<string,Track[]>=o.subMap||{}
  const focus=paths.includes(pinned)?pinned:current||paths[0]||''
  const info=catalog[focus] || blank
  const selected=map[focus] || []
  const editor=useRef({o,patch})
  editor.current={o,patch}
  const scanKey=JSON.stringify([paths,o.externalFiles,o.subFolder,manual,o.subRevision])
  const previewKey=JSON.stringify([focus,selected,at,action,o.fontsDir])
  useEffect(()=>{
    if(info.duration && info.duration<=1.2)time(String(Math.floor(info.duration*500)/1000))
  },[focus,info.duration])
  const previewId=useRef(0)
  const inFlight=useRef('')
  const stop=()=>{
    if(inFlight.current)api('cancelPreview',{key:inFlight.current}).catch(()=>{})
    inFlight.current=''
    previewId.current++
  }
  useEffect(()=>pin(''),[current])
  useEffect(()=>{show('');error('');wait(false);return stop},[previewKey])
  useEffect(()=>{
    let live=true
    const result:Record<string,Result>={}
    const list = [...paths]
    if(current && list.includes(current))list.unshift(...list.splice(list.indexOf(current),1))
    if(!paths.length){store({});busy(false);return}
    busy(true)
    let next=0
    async function worker(){
      while(live && next<list.length){
        const p=list[next++]
        const extra=[...(o.externalFiles||[]),...(manual[p]||[])]
        try{result[p]=await api('subtitleList',{path:p,folder:o.subFolder,extra})}
        catch(e:any){result[p]={...blank,warnings:[e.message]}}
        if(live && (p===current || Object.keys(result).length%10===0))store({...result})
      }
    }
    Promise.all([worker(),worker()]).then(()=>{
      if(!live)return
      const {o:state,patch:update}=editor.current
      const next: Record<string,Track[]>={}
      for(const path of paths){
        const previous: Track[]|undefined=state.subMap?.[path]
        const available=result[path].tracks
        if(previous?.length) {
          next[path]=previous.filter(t=>available.some(candidate=>key(t)===key(candidate)))
        } else {
          next[path]=recommend(available,state.subRule||{},state.subAction||'burn')
          if(!next[path].length && paths.length===1 && available.length===1 && available[0].match==='manual' && state.subAction!=='dual')next[path]=available
        }
      }
      store(result);busy(false);update({subMap:next})
    })
    return ()=>{live=false}
  },[scanKey,version])
  function choose(items:Track[]){patch({subMap:{...map,[focus]:items}})}
  function toggle(item:Track) {
    if(selected.some(t=>key(t)===key(item))) choose(selected.filter(t=>key(t)!==key(item)))
    else if(action==='burn')choose([item])
    else if(action==='dual'&&selected.length===2)notify('请先取消一条字幕，再选择其他轨道。')
    else choose([...selected,item])
  }
  async function pick(kind:string){
    try{
      const paths=await api('pick',kind==='external'?{kind:'files',filter:'subtitle'}:{kind:'folder'})
      if(!paths?.length)return
      if(kind==='external'){
        const merged=[...new Set([...(manual[focus]||[]), ...paths])] as string[]
        setManual({...manual,[focus]:merged})
        const result:Result=await api('subtitleList',{path:focus,extra:paths})
        const matches=result.tracks.filter(t=>t.path && paths.some((p:string)=>p.toLowerCase().replace(/\.sub$/,'.idx')===t.path!.toLowerCase()))
        if(matches.length===1 && action==='burn'){
          const state=editor.current
          state.patch({subMap:{...state.o.subMap,[focus]:matches}})
        }
      }else patch({[kind]:paths[0]})
    }catch(e:any){notify(e.message,true)}
  }
  function apply(){
    const next=Object.fromEntries(paths.map(p=>[p,recommend(catalog[p]?.tracks||[],rule,action)]))
    patch({subMap:next})
    notify('已匹配 '+Object.values(next).filter(items=>items.length).length+' / '+paths.length+' 个视频。剩余文件请手动选轨。')
  }
  async function render(){
    const id=++previewId.current
    const value=Number(at)
    if(!at.trim()||!Number.isFinite(value)||value<0||(info.duration && value>=info.duration))return error('请输入视频时长范围内的秒数。')
    wait(true);error('');show('');inFlight.current=crypto.randomUUID()
    try{
      const src=await api('subtitlePreview',{key:inFlight.current,path:focus,time:value,options:{
        mode:'subtitle',subs:action==='dual'?selected:[selected[0]],subAction:action==='dual'?'dual':'burn',fontsDir:o.fontsDir
      }})
      if(id===previewId.current)show(src)
    }catch(e:any){if(id===previewId.current)error(e.message)}
    finally{if(id===previewId.current){inFlight.current='';wait(false)}}
  }
  const burn=['burn','dual','separate'].includes(action)
  const ready=paths.filter(p=>enough(map[p]?.length||0,action)).length
  return <section className="subs" aria-label="字幕轨道">
    <div className="sub-line">
      <label>处理方式<select value={action} onChange={e=>{
        const a=e.currentTarget.value
        const subMap=Object.fromEntries(paths.filter(p=>map[p]).map(p=>[p,map[p].slice(0,a==='burn'?1:a==='dual'?2:undefined)]))
        patch({subAction:a,subMap,keepSubs:false,...(a==='soft'?{target:'MKV'}:{})})
      }}>{Object.entries(actions).map(([v,t])=><option value={v} key={v}>{t}</option>)}</select></label>
      <span>{({burn:'字幕永久写入画面。',dual:'先选下方字幕，再选上方字幕。图形字幕建议先预览。',separate:'每条字幕分别输出一个视频。',soft:'输出 MKV，所选字幕可在播放器中切换。',extract:'将所选轨道另存为独立字幕文件。'} as Record<string,string>)[action]}</span>
    </div>
    <details className="sub-fold">
      <summary>批量匹配与字幕目录</summary>
      <div className="sub-rule">
        <label>字幕来源<select value={rule.source||''} onChange={e=>patch({subRule:{...rule,source:e.target.value}})}><option value="">自动</option><option value="inside">只选内封</option><option value="outside">只选外挂</option></select></label>
        <label>首选语言<select value={rule.language||''} onChange={e=>patch({subRule:{...rule,language:e.target.value}})}><option value="">不限语言</option>{Object.entries(languages).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>
        <label>标题或格式<input value={rule.keyword||''} placeholder="如 简日双语" onChange={e=>patch({subRule:{...rule,keyword:e.target.value}})}/></label>
      </div>
      <div className="sub-line"><button onClick={()=>pick('subFolder')}><FolderOpen size={16}/>字幕目录</button><span title={o.subFolder}>{o.subFolder||'自动查找同目录下的同名或同集字幕'}</span>{o.subFolder&&<button aria-label="移除字幕目录" onClick={()=>patch({subFolder:''})}><X size={15}/></button>}</div>
      <div className="sub-line">{action==='dual'?<span>双轨需要逐个指定上下顺序。</span>:<><button disabled={!paths.length||loading} onClick={apply}>重新匹配全部</button><span>覆盖当前选轨，多个同级候选留待确认。</span></>}</div>
    </details>
    {!paths.length?<p className="sub-hint">添加视频后，可在这里选择内封字幕或添加外挂字幕。</p>:<>
      <div className="sub-line">
        <label className="sub-path">逐文件选轨<select value={focus} onChange={e=>pin(e.target.value)}>{paths.map(p=><option key={p} value={p} title={p}>{enough(map[p]?.length||0,action)?'已选择':'待确认'} · {file(p)}</option>)}</select></label>
        <span role="status">{loading?'正在读取轨道…':ready+' / '+paths.length+' 已选择'}</span>
        <button className="icon" onClick={()=>reload(n=>n+1)} disabled={loading} aria-label="重新读取轨道"><RefreshCw size={16}/></button>
        <button onClick={()=>pick('external')}><Captions size={16}/>添加外挂</button>
      </div>
      {info.warnings.map((w,i)=><p role="alert" key={i}>{w}</p>)}
      {!info.tracks.length && !loading && <p className="sub-hint">未找到字幕。请选择 ASS、SSA、SRT、VTT、SUP、MKS 或 IDX + SUB 文件。</p>}
      {info.tracks.length>0 && <div className="sub-tracks">{info.tracks.map(t=>{
        const pos=selected.findIndex(a=>key(a)===key(t))
        return <div className="sub-track" key={key(t)} data-selected={pos>=0}>
          <label title={t.path||t.label}>
            <input type={action==='burn'?'radio':'checkbox'} name="caption" checked={pos>=0} onChange={()=>toggle(t)}/>
            <span><b>{t.label}</b><small>{t.path?'外挂 · '+matchText[t.match]:'内封 · #'+t.index}{t.default?' · 默认':''}{t.forced?' · 强制':''}</small></span>
          </label>
          <span>{languages[t.lang]||t.lang||'未标注'} · {t.codec}</span>
          {pos>=0 && <label className="sub-offset">
            {action==='dual'?(pos?'上方':'下方'):'偏移'}
            <input aria-label={t.label+' 偏移秒数'} type="number" step=".1" value={selected[pos].offset??0}
             onChange={e=>choose(selected.map((v,i)=>i===pos?{...v,offset:e.target.value}:v))}
             onBlur={()=>{if(selected[pos]?.offset==='')choose(selected.map((v,i)=>i===pos?{...v,offset:0}:v))}}/>秒</label>}
        </div>
      })}</div>}
      {selected.length>0&&<small>偏移为正时延后显示，负数提前。{info.fonts.length?'内封字体 '+info.fonts.length+' 个。':''}</small>}
      {action==='soft'&&<label className="sub-keep"><input type="checkbox" checked={!!o.keepSubs} onChange={e=>patch({keepSubs:e.target.checked,target:'MKV'})}/>同时保留其他内封字幕轨</label>}
      {burn && <>
        <div className="sub-line">
          <label className="sub-time">预览时间（秒）<input type="number" min="0" step=".1" value={at} onChange={e=>time(e.target.value)}/></label>
          <button disabled={pending||!enough(selected.length,action)} onClick={render}><ImagePlay size={16}/>{pending?'正在渲染…':action==='separate'?'预览首轨':'预览画面'}</button>
          {pending&&<button onClick={()=>{stop();wait(false)}}>取消预览</button>}
          <button onClick={()=>pick('fontsDir')}>字体目录</button>
          {o.fontsDir&&<><span title={o.fontsDir}>{file(o.fontsDir)}</span><button className="icon" aria-label="移除字体目录" onClick={()=>patch({fontsDir:''})}><X size={16}/></button></>}
        </div>
        <label className="sub-keep"><input type="checkbox" checked={!!o.keepSubs} onChange={e=>patch(e.target.checked?{keepSubs:true,target:'MKV'}:{keepSubs:false})}/>保留其他内封字幕轨（输出 MKV）</label>
        {failure&&<p role="alert">{failure}</p>}
        {preview&&<figure><img alt="所选字幕压制预览" src={preview}/><button aria-label="收起预览" className="icon" onClick={()=>show('')}><X size={15}/></button></figure>}
      </>}
    </>}
  </section>
}
