/** 个人资料、知识、记忆和报告的管理窗口。通过 api.ts 与 FastAPI 通讯。 */
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { LogOut, Trash2, X } from 'lucide-react'
import { api, describe, type Person } from './api'
import { Downloads } from './Answer'

const tabs = {documents:'知识库',reports:'我的报告',memories:'长期记忆',profile:'个人设置'}
export type Tab = keyof typeof tabs
type Props = {
  tab:Tab; me:Person; close:()=>void; open:(id:string)=>void
  update:(person:Person)=>void;logout:()=>Promise<void>
}
type Entry = {
  id:string; name?:string; title?:string; conversation_id?:string
  created_at?:string; text?:string; chunks?:number
}

/** 使用原生 dialog 实现焦点约束与键盘交互。 */
export function Resources(props:Props){
  const ref = useRef<HTMLDialogElement>(null)
  const [tab,show] = useState(props.tab)
  useEffect(()=>{ref.current!.showModal()},[])
  return <dialog className="panel" aria-label={tabs[tab]} ref={ref} onClose={props.close}>
    <div className="row"><h2>{tabs[tab]}</h2><button aria-label="关闭" onClick={props.close}><X/></button></div>
    <div className="row tabs">{(Object.keys(tabs) as Tab[]).map(key=><button key={key}
      aria-pressed={key===tab} onClick={()=>show(key)}>{tabs[key]}</button>)}</div>
    {tab==='profile'?<Profile {...props}/>:<Catalog key={tab} {...props} tab={tab}/>}
  </dialog>
}

/** 将默认品牌和图表偏好交给服务端存储，刷新后可恢复。 */
function Profile({me,logout,update}:Props){
  const [note,notify]=useState('')
  /** 提交选中的图表和默认品牌。 */
  async function save(e:FormEvent<HTMLFormElement>){
    e.preventDefault()
    const form=new FormData(e.currentTarget)
    try{
      const values={brands:form.getAll('brand'),chart:form.get('chart')}
      update(await api<Person>('/preferences','PUT',values))
      notify('偏好已保存')
    }catch(e){notify(describe(e))}
  }
  return <form className="prefs" onSubmit={save}>
    <p>{me.name} · {me.email}<br/>授权市场　{me.markets.join('、')}</p>
    <div><strong>默认品牌</strong>　<small>留空表示不限品牌</small></div>
    <div className="row">{(me.brands||['BYD','MG','VW']).map(value=><label key={value}>
      <input type="checkbox" name="brand" value={value} defaultChecked={me.preferences.brands?.includes(value)}/>{value}</label>)}</div>
    <label>图表偏好<select name="chart" defaultValue={me.preferences.chart||'auto'}>
      <option value="auto">自动选择</option><option value="bar">柱状图</option>
      <option value="line">折线图</option><option value="table">表格</option></select></label>
    <div role="status">{note}</div>
    <div className="row"><button className="primary">保存偏好</button>
      <button type="button" onClick={()=>logout().catch(e=>notify(describe(e)))}><LogOut/>退出登录</button></div>
  </form>
}

/** 按资源类别显示表单，提醒同名更新、隐私和大小约束。 */
function Upload({tab,send}:{tab:Tab;send:(e:FormEvent<HTMLFormElement>)=>void}){
  if(tab==='reports')return <p>完成分析后，可在这里下载报告或回到原对话。</p>
  return <form className="prefs" onSubmit={send}>
    {tab==='memories'?<label>添加一条可供后续对话检索的记忆
      <textarea name="text" placeholder="例如：我们关注的重点市场是意大利。" maxLength={800} rows={3} required/></label>:
      <label>选择文件（最多 4 MiB）
        <input type="file" name="file" accept=".md,.txt,.pdf,.docx,.xlsx" required/>
        <small>支持 MD、TXT、PDF、DOCX 和 XLSX。同名上传会更新原资料。</small></label>}
    <small>仅提交获授权的内容。在线分析可能向已配置的模型服务发送相关片段。</small>
    <button className="primary">{tab==='documents'?'上传并索引':'保存记忆'}</button>
  </form>
}

/** 提交前检查同名知识文件的覆盖意图。 */
function payload(tab:Tab,form:HTMLFormElement,rows:Entry[]){
  const values=new FormData(form)
  if(tab==='memories')return {text:values.get('text')}
  const file=values.get('file') as File
  if(rows.some(d=>d.name===file.name)&&!confirm('要更新同名知识文档吗？'))return
  return values
}

/** 对资料变更进行串行处理，服务端失败时保留原列表与输入。 */
function Catalog({tab,open,me}:Props){
  const [rows,set]=useState<Entry[]>([])
  const [busy,wait]=useState(true)
  const [error,warn]=useState('')
  const path='/'+tab
  /** 执行写入或删除，随后获取最新列表。 */
  async function change(key?:string,value?:unknown){
    wait(true);warn('')
    try{
      if(key)await api(path+'/'+key,'DELETE')
      if(value)await api(path,'POST',value)
      set(await api<Entry[]>(path))
      return true
    }catch(e){warn(describe(e))}
    finally{wait(false)}
  }
  useEffect(()=>{change()},[])
  /** 成功后清空输入，方便继续添加。 */
  async function send(e:FormEvent<HTMLFormElement>){
    e.preventDefault()
    const form=e.currentTarget
    const value=payload(tab,form,rows)
    if(value&&await change(undefined,value))form.reset()
  }
  return <fieldset disabled={busy}>
    {(me.role!=='viewer'||tab==='reports')&&<Upload tab={tab} send={send}/>}
    <div role="status">{busy?'正在处理…':!rows.length&&!error?'暂无记录':''}</div>
    <p className="error" role="alert">{error}</p>
    <Entries rows={rows} open={open} remove={key=>change(key)}/>
  </fieldset>
}

/** 文档显示片段数，报告提供回到对话和两种格式的下载入口。 */
function Entries({rows,open,remove}:{rows:Entry[];open:Props['open'];remove:(id:string)=>void}){
  return <ul className="entries">{rows.map(item=><li key={item.id}>
    <div className="row">
      <div>{item.conversation_id?<button onClick={()=>open(item.conversation_id!)}>{item.title}</button>:item.name||item.text}
        <small>{item.created_at&&new Date(item.created_at).toLocaleDateString()}
          {item.chunks!=null&&' · '+item.chunks+' 个片段'}</small></div>
      {!item.conversation_id&&<button aria-label="删除记录" onClick={()=>{if(confirm('确认删除这条记录？'))remove(item.id)}}><Trash2/></button>}
    </div>
    {item.conversation_id&&<Downloads id={item.id}/>}
  </li>)}</ul>
}

