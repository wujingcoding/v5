/** 展示工具结果、证据和审批，调用后端反馈与导出接口。由 Thread 使用。 */
import { useState, lazy, Suspense } from 'react'
import { Check, Copy, ThumbsDown, ThumbsUp, Download } from 'lucide-react'
import { api, describe, type Message, type Result, type ChartMode } from './api'

const Visualization = lazy(()=>import('./Visualization'))
type Props = {data:Message; blocked:boolean; resume:(yes:boolean)=>void; mode:ChartMode}

/** 发起浏览器下载，不在客户端拼装或重算业务指标。 */
export function Downloads({id}:{id:string}){
  const base='/api/reports/'+id
  return <div className="row downloads"><a href={base+'.md'} download><Download/> Markdown</a>
    <a href={base+'.xlsx'} download><Download/> Excel</a></div>
}

/** 展开执行步骤、SQL 及原始引用，全部用 React 文本节点显示。 */
function Evidence({result:r}:{result:Result}){
  return <>
    {r.sources?.map((source,i)=><details key={i}><summary>{source.section || '业务规则'} · {source.source}</summary>
      <blockquote>{source.text}</blockquote></details>)}
    {!!(r.steps?.length||r.sql)&&<details><summary>查看执行详情 {r.elapsed_ms!=null&&'· '+r.elapsed_ms+' ms'}</summary>
      <ol>{r.steps?.map((step,i)=><li key={i}>{step}</li>)}</ol>{r.sql&&<pre>{r.sql}</pre>}</details>}
    {r.report_id&&<Downloads id={r.report_id}/>}
  </>
}

/** 支持复制原文及逐条反馈。 */
function Feedback({data}:{data:Message}){
  const [vote,setVote]=useState(0)
  const [copied,copy]=useState(false)
  const [error,warn]=useState('')
  /** 用户可再次评价以更新之前的反馈。 */
  async function rate(rating:number){
    const comment = rating<0 ? prompt('哪里还需要改进？可留空提交。') : ''
    if(comment===null)return
    try{await api('/messages/'+data.id+'/feedback','POST',{rating,comment});setVote(rating);warn('')}
    catch(e){warn(describe(e))}
  }
  /** 把本条回复复制到剪贴板。 */
  async function duplicate(){
    try{await navigator.clipboard.writeText(data.content);copy(true);warn('')}
    catch{warn('浏览器无法复制，请选中原文复制。')}
  }
  return <div className="row feedback">
    <button onClick={duplicate} title="复制" aria-label="复制">{copied?<Check/>:<Copy/>}</button>
    <button onClick={()=>rate(1)} title="有帮助" aria-label="有帮助" aria-pressed={vote===1}><ThumbsUp/></button>
    <button onClick={()=>rate(-1)} title="需改进" aria-label="需改进" aria-pressed={vote===-1}><ThumbsDown/></button>
    <small role="status">{error|| (vote?'已提交反馈':copied?'已复制':'')}</small>
  </div>
}

/** 历史审批不会重复触发，待审批时使用原 run_id 恢复图。 */
export function Answer({data,blocked,resume,mode}:Props){
  const r = data.result
  return <article>
    <div className="row byline"><img src="/mark.svg" alt=""/>Dealer Atlas{r?.as_of&&<small>快照 {r.as_of}</small>}</div>
    <p>{data.content}</p>
    {r?.table&&<Suspense fallback={<p>准备数据表…</p>}><Visualization table={r.table} id={data.id}
      mode={mode==='auto'?r.chart||mode:mode}/></Suspense>}
    {r&&<Evidence result={r}/>}
    {r?.status==='approval'&&!blocked&&<div className="row approval">
      <button className="primary" onClick={()=>resume(true)}>确认执行</button>
      <button onClick={()=>resume(false)}>拒绝</button></div>}
    <Feedback data={data}/>
  </article>
}

