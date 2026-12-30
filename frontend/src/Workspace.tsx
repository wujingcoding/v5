/** 工作区的对话、侧栏与资源面板。登录成功后由 App 挂载。 */
import { useEffect, useRef, useState } from 'react'
import { BookOpen, FileChartColumn, Menu, MessagesSquare, Plus, Search, Settings2, SquarePen, Trash2, X } from 'lucide-react'
import { api, describe, type Person, type Conversation } from './api'
import { useChat, type Chat } from './useChat'
import { Resources, type Tab } from './Resources'
import { Thread } from './Thread'

type Props = {me:Person; update:(p:Person|null)=>void}
type NavProps = {menu:(t:Tab)=>void; chat:Chat; me:Person; close:()=>void}

/** 检索标题和消息。输入停止 250 毫秒再查询，避免旧结果覆盖新结果。 */
function History({chat,close}:Pick<NavProps,'chat'|'close'>){
  const [search,filter] = useState('')
  const [hits,found] = useState<Conversation[]>([])
  const query = search.trim()
  useEffect(()=>{
    if(!query)return
    const controller=new AbortController()
    const timer=setTimeout(()=>{
      api<Conversation[]>('/conversations?search='+encodeURIComponent(query),'GET',undefined,controller.signal)
        .then(found).catch(e=>{if(!controller.signal.aborted)chat.warn(describe(e))})
    },250)
    return ()=>{clearTimeout(timer);controller.abort()}
  },[query,chat.items,chat.warn])
  const rows = query?hits:chat.items
  const fail = (e:unknown)=>chat.warn(describe(e))
  return <div className="history">
    <label className="search"><Search/><input type="search" placeholder="搜索对话" maxLength={100} value={search}
      onChange={e=>filter(e.target.value)} aria-label="搜索对话"/></label>
    <h2>最近对话</h2>
    {!rows.length&&!chat.loading&&<p>{search?'没有匹配的对话':'你的对话会自动保存在这里。'}</p>}
    <ul>{rows.map(row=><li key={row.id} className={chat.view.id===row.id?'selected':''}>
      <button className="pick" aria-current={chat.view.id===row.id} title={row.title} onClick={()=>{close();chat.select(row.id)}}>
        <MessagesSquare/><span>{row.title}</span></button>
      <button title="重命名" aria-label="重命名" onClick={()=>chat.edit(row).catch(fail)}><SquarePen/></button>
      <button title="删除对话" aria-label="删除对话" onClick={()=>chat.remove(row).catch(fail)}><Trash2/></button>
    </li>)}</ul>
  </div>
}

/** 共享桌面侧栏和移动抽屉的导航内容。 */
function Sidebar({menu,chat,me,close}:NavProps){
  return <nav aria-label="工作区菜单">
    <div className="row logo"><img src="/mark.svg" alt=""/>Dealer Atlas
      <button className="mobile" aria-label="关闭菜单" onClick={close}><X/></button></div>
    <fieldset disabled={chat.busy||chat.loading}>
      <button className="primary" onClick={()=>{close();chat.select('')}}><Plus/>新建对话</button>
      <button onClick={()=>menu('reports')}><FileChartColumn/>我的报告</button>
      <button onClick={()=>menu('documents')}><BookOpen/>知识库</button>
      <History chat={chat} close={close}/>
    </fieldset>
    <button className="account" disabled={chat.busy} onClick={()=>menu('profile')} aria-label="个人设置">
      <b>{me.name.slice(0,1)}</b><span>{me.name}<small>{me.email}</small></span><Settings2/></button>
  </nav>
}

/** 原生模态抽屉提供移动端焦点约束与 Esc 关闭。 */
export function Workspace({me,update}:Props){
  const chat = useChat(me.id)
  const [tab,show] = useState<Tab>()
  const drawer = useRef<HTMLDialogElement>(null)
  const close = ()=>drawer.current?.close()
  const menu = (t:Tab)=>{close();show(t)}
  const side = {chat,me,menu,close}
  const title = chat.items.find(c=>c.id===chat.view.id)?.title || '渠道数据助手'
  useEffect(()=>{document.title=title+' · Dealer Atlas';return ()=>{document.title='Dealer Atlas'}},[title])
  return <div className="workspace">
    <aside><Sidebar {...side}/></aside>
    <dialog ref={drawer} className="drawer"><Sidebar {...side}/></dialog>
    <main>
      <header className="row"><button className="mobile" aria-label="菜单" onClick={()=>drawer.current?.showModal()}><Menu/></button>
        <h1>{title}</h1><span className="flag">{me.mode==='demo'?'规则模式':'Qwen'} · 合成数据</span></header>
      <Thread chat={chat} me={me}/>
    </main>
    {tab&&<Resources tab={tab} me={me} update={p=>update(p)} close={()=>show(undefined)}
      open={id=>{show(undefined);chat.select(id)}} logout={()=>api('/auth/logout','POST').then(()=>update(null))}/>}
  </div>
}

