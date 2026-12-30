/** 对话内容、示例和提问框，使用 useChat 控制器，由 Workspace 渲染。 */
import { useEffect, useRef, useState } from 'react'
import { ArrowUp, ArrowUpRight, BookOpenText, ChartColumn, FileChartLine, MapPinned, Square, X } from 'lucide-react'
import type { Chat } from './useChat'
import { describe, type Person } from './api'
import { Answer } from './Answer'

const examples=[
  {title:'网点与口径',text:'德国比亚迪有多少家？统计口径是什么？',icon:MapPinned},
  {title:'趋势分析',text:'意大利比亚迪近三个月的网点数量变化',icon:ChartColumn},
  {title:'知识检索',text:'未覆盖与零匹配有什么区别？',icon:BookOpenText},
  {title:'生成报告',text:'分析德国、法国、意大利比亚迪与名爵的渠道布局，生成报告',icon:FileChartLine}
]

/** 点击示例可直接发起一次真实查询。 */
function Welcome({chat,me}:{chat:Chat;me:Person}){
  return <div className="intro">
    <div className="introHead"><div><p>你好，{me.name}</p><h2>今天想了解哪个市场？</h2></div><img src="/atlas.svg" alt=""/></div>
    <div className="examples">{examples.map(item=><button key={item.title} onClick={()=>chat.submit(item.text)}>
      <b><item.icon/>{item.title}<ArrowUpRight/></b><span>{item.text}</span></button>)}</div>
  </div>
}

/** 区分中文输入法确认与回车发送。 */
function Composer({chat}:{chat:Chat}){
  const [draft,write] = useState('')
  const input = useRef<HTMLTextAreaElement>(null)
  const awaiting=chat.awaiting
  useEffect(()=>{if(!chat.busy&&!chat.loading&&matchMedia('(min-width: 801px)').matches)input.current?.focus({preventScroll:true})},[chat.busy,chat.loading])
  /** 同一个发送入口处理按钮和回车。 */
  function send(){
    if(!draft.trim()||chat.busy||chat.loading||awaiting)return
    chat.submit(draft.trim());write('')
  }
  return <footer><div className="compose">
    <textarea ref={input} rows={2} maxLength={1500} value={draft} onChange={e=>write(e.target.value)} aria-label="输入问题"
      placeholder={awaiting?'请先确认执行或拒绝本次分析':'询问网点数量、城市分布或品牌变化…'} disabled={chat.loading||chat.busy||awaiting}
      onKeyDown={e=>{if(!e.nativeEvent.isComposing&&e.key==='Enter'&&!e.shiftKey){e.preventDefault();send()}}}/>
    <div className="row"><small>Enter 发送 · Shift + Enter 换行</small>
      {chat.busy?<button disabled={chat.stopping||!chat.run} aria-label="停止生成" title="停止生成"
        onClick={()=>chat.cancel().catch(e=>chat.warn(describe(e)))}><Square fill="currentColor"/></button>:
        <button className="send" disabled={chat.loading||!draft.trim()||awaiting} onClick={send} aria-label="发送"><ArrowUp/></button>}</div>
  </div></footer>
}

/** 有新回复时滚动到底部。用户向上阅读时暂停自动跟随。 */
export function Thread({chat,me}:{chat:Chat;me:Person}){
  const scroller = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  const messages = chat.view.messages
  useEffect(()=>{follow.current=true},[chat.view.id,chat.busy])
  useEffect(()=>{const node=scroller.current!;if(follow.current)node.scrollTop=node.scrollHeight},[messages,chat.answer,chat.phase,chat.busy])
  return <>
    <div className="thread" ref={scroller} onScroll={e=>{const t=e.currentTarget;follow.current=t.scrollHeight-t.scrollTop-t.clientHeight<110}}>
      {chat.loading?<div className="skeleton" role="status">正在读取历史对话…</div>:
        !messages.length&&!chat.busy?<Welcome me={me} chat={chat}/>:<div className="messages">
          {messages.map((m,i)=>m.role==='user'?<p className="bubble" key={m.id}>{m.content}</p>:
            <Answer key={m.id} data={m} blocked={chat.busy||!chat.awaiting||i!==messages.length-1} mode={me.preferences.chart}
              resume={approved=>chat.submit('',{id:m.result!.run_id,approved})}/>)}
          {chat.busy&&chat.phase&&<div className="stream"><div role="status">{chat.stopping?'正在停止…':chat.phase}</div><p>{chat.answer}</p></div>}
        </div>}
    </div>
    {chat.error&&<div className="problem row" role="alert">{chat.error}<button aria-label="关闭提示" onClick={()=>chat.warn('')}><X/></button></div>}
    <Composer chat={chat} key={chat.view.id}/>
  </>
}

