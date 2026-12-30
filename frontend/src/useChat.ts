/** 会话与流式任务的控制器，依赖 api.ts。Workspace 使用此 Hook 绑定界面。 */
import { useCallback, useEffect, useState } from 'react'
import { api, describe, stream, type Conversation, type Message, type Packet } from './api'

export type Chat = ReturnType<typeof useChat>
type View = { id:string; messages:Message[] }
const empty:View = {id:'',messages:[]}

/** 会话目录及选中项只存 ID，历史记录和授权由服务端提供。 */
function useHistory(owner:string){
  const key = 'atlas:active:'+owner
  const [view,setView] = useState<View>(empty)
  const [items,setItems] = useState<Conversation[]>([])
  const [loading,setLoading] = useState(true)
  const [error,warn] = useState('')
  const refresh = useCallback(async()=>{const rows = await api<Conversation[]>('/conversations'); setItems(rows); return rows},[])
  const select = useCallback(async(id:string)=>{
    setLoading(true)
    warn('')
    try {
      const messages = id ? await api<Message[]>('/conversations/'+id+'/messages') : []
      setView({id,messages})
      localStorage.setItem(key,id)
    } catch(e){ warn(describe(e)) }
    finally{ setLoading(false) }
  },[key])
  useEffect(()=>{
    refresh().then(rows=>{
      const last = localStorage.getItem(key) ?? rows[0]?.id
      return select(rows.find(item=>item.id===last)?.id ?? '')
    }).catch(e=>{warn(describe(e));setLoading(false)})
  },[key,refresh,select])
  return {view,setView,items,loading,error,warn,refresh,select,key}
}

/** 重命名及删除会话，删除正在显示的会话后清除浏览器指针。 */
function actions(history:ReturnType<typeof useHistory>){
  /** 修改会话标题。 */
  async function edit(row:Conversation){
    const title = prompt('重命名对话',row.title)?.trim()
    if(!title || title === row.title) return
    await api('/conversations/'+row.id,'PATCH',{title})
    await history.refresh()
  }
  /** 确认后移除会话及关联数据。 */
  async function remove(row:Conversation){
    if(!confirm('删除「'+row.title+'」和对应的对话记录？'))return
    await api('/conversations/'+row.id,'DELETE')
    if(row.id===history.view.id) await history.select('')
    await history.refresh()
  }
  return {edit,remove}
}

/** 汇总中间事件。最终消息由服务端回填，避免客户端写出重复历史。 */
function useProgress(){
  const [busy,pending] = useState(false)
  const [run,started] = useState('')
  const [stopping,stop] = useState(false)
  const [answer,write] = useState('')
  const [phase,step] = useState('')
  /** 重置上次进度。 */
  function begin(){
    pending(true); started(''); write(''); step('准备分析…'); stop(false)
  }
  /** 将增量文本接到上一次文本后面。 */
  function receive(event:Packet){
    if(event.type==='start') started(event.run_id)
    if(event.type==='step') step(event.text)
    if(event.type==='delta') write(old=>old+event.text)
    if(event.type==='done'){write('');step('');started('')}
  }
  /** 请求服务器停止任务，等待它回传终态。 */
  async function cancel(id=run){
    if(!id||stopping)return
    stop(true)
    try{await api('/runs/'+id+'/cancel','POST')}
    catch(err){stop(false); throw err}
  }
  return {phase,begin,receive,answer,run,cancel,busy,stopping,pending}
}

/** 刷新后只轮询仍在执行或正在取消的任务，拿到终态后重读消息。 */
function useRecovery(history:ReturnType<typeof useHistory>,busy:boolean){
  const {id,messages}=history.view
  const active=history.items.find(row=>row.id===id)?.active_run
  const last=messages.at(-1)?.result
  const [pending,set]=useState('')
  const [expired,expire]=useState('')
  useEffect(()=>{
    if(!active||busy||history.loading)return
    let timer=0,closed=false
    /** 只有用户还在原会话时才应用结果。 */
    async function check(key:string){
      const run=await api<{status:string;expired?:boolean}>('/runs/'+key)
      if(closed)return
      if(run.expired){
        expire(key);history.warn('原任务已过期，请重新提问。')
      }else if(run.status==='running'||run.status==='cancelling'){
        set(key)
        timer=window.setTimeout(poll,1500)
      }else if(last?.run_id!==key||last.status!==run.status){
        await reload(history,id)
      }
      if(!timer&&!closed)set('')
    }
    const poll=()=>{timer=0;check(active).catch(e=>{if(!closed){set('');history.warn(describe(e))}})}
    poll()
    return ()=>{closed=true;clearTimeout(timer);set('')}
  },[active,id,busy,history.loading,last?.run_id,last?.status])
  return {pending,awaiting:last?.status==='approval'&&active!==null&&last.run_id!==expired}
}

/** 运行一次提问或审批。网络异常后同样重新读取服务端消息。 */
export function useChat(owner:string){
  const history = useHistory(owner)
  const flow = useProgress()
  const recovery=useRecovery(history,flow.busy)
  /** 新会话首次发送时创建 ID，后续复用。 */
  async function submit(text:string, resume?:{id:string; approved:boolean}){
    if(flow.busy||recovery.pending||history.loading||(!text.trim()&&!resume)) return
    let id = history.view.id
    flow.begin()
    history.warn('')
    try {
      if(!id)id = (await api<Conversation>('/conversations','POST',{})).id
      localStorage.setItem(history.key,id)
      if(!resume)history.setView(v=>({id,messages:[...v.messages,{id:'sending',role:'user',content:text,created_at:''}]}))
      const url = resume?'/runs/'+resume.id+'/resume':'/chat'
      const body = resume?{approved:resume.approved}:{conversation_id:id,message:text}
      await stream(url,body,event=>{
        flow.receive(event)
        if(event.type==='done')history.setView(v=>({id,messages:[...v.messages,event.message]}))
      })
    }catch(e){ history.warn(describe(e)) } finally {
      if(id) await reload(history,id)
      flow.pending(false)
    }
  }
  const run=recovery.pending||flow.run
  return {...history,...actions(history),...flow,submit,run,cancel:()=>flow.cancel(run),
    busy:flow.busy||!!recovery.pending,awaiting:recovery.awaiting,
    phase:recovery.pending?'上次任务仍在执行，等待结果…':flow.phase}
}

/** 合并服务端最终结果，包含取消和审批后的状态变动。 */
async function reload(history:ReturnType<typeof useHistory>,id:string){
  try{
    const messages = await api<Message[]>('/conversations/'+id+'/messages')
    history.setView(v=>v.id===id?{id,messages}:v)
    await history.refresh()
  } catch(e){ history.warn(describe(e)) }
}

