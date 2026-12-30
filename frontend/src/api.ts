/** 描述后端数据契约。供认证、会话与工作区调用，统一处理同源 API 及 SSE。 */
export type ChartMode = 'auto'|'bar'|'line'|'table'
export type Person = {
  id: string; email: string; name: string; tenant: string; role: string; markets: string[]; brands:string[]
  preferences: {brands: string[]; chart: ChartMode}; mode: 'demo'|'qwen'
}
export type Conversation = { id:string; title:string; updated_at:string; active_run?:string|null }
export type Grid = {columns:string[]; rows:(string|number|null)[][]}
export type Result = {
  status:string; route:string; steps:string[]; run_id:string
  report_id?:string; sql?:string; table?:Grid; chart?:ChartMode; as_of?:string; elapsed_ms?:number
  sources?: {source:string; section:string; text:string; score:number}[]
}
export type Message = {id:string; role:'user'|'assistant'; content:string; created_at:string; result?:Result}
export type Packet = {type:'start'; run_id:string} | {type:'step'|'delta'|'error'; text:string}
  | {type:'done'; message:Message}

/** 得到带状态码的错误，避免把 401 误认为普通网络失败。 */
export class ApiError extends Error {
  /** 保存状态码及服务端可展示的错误信息。 */
  constructor(public status:number, text:string){super(text)}
}

/** 发送 JSON 或表单。认证仅使用同源会话 Cookie。 */
async function request(url:string, method:string, value?:unknown, signal?:AbortSignal){
  const isFile = value instanceof FormData
  const body = isFile ? value : JSON.stringify(value)
  const headers = body && !isFile ? {'Content-Type':'application/json'} : undefined
  const res = await fetch('/api'+url, {method, body, headers, signal, cache:'no-store'})
  if(res.ok) return res
  const data = await res.json().catch(()=>({}))
  if(res.status === 401 && !url.startsWith('/auth/')) dispatchEvent(new Event('atlas:expired'))
  const detail = typeof data.detail === 'string' ? data.detail : data.detail?.[0]?.msg
  throw new ApiError(res.status, detail || '请求失败，请检查输入 ('+res.status+')')
}

/** 统一处理有内容和空内容的成功响应。 */
export async function api<T=void>(url:string, method='GET', value?:unknown, signal?:AbortSignal):Promise<T>{
  const response = await request(url,method,value,signal)
  const text = await response.text()
  return (text ? JSON.parse(text) : undefined) as T
}

/** 按 SSE 帧边界解析数据，多字节中文可跨任意网络包。 */
function decodeEvent(frame:string):Packet|undefined{
  const data = frame.split(/\r?\n/).filter(s=>s.startsWith('data:')).map(s=>s.slice(5).trimStart()).join('\n')
  if(data) return JSON.parse(data)
}

/** POST 后持续读取事件。连接提前结束时保留服务端已落库的消息。 */
export async function stream(url:string, body:unknown, receive:(e:Packet)=>void){
  const response = await request(url,'POST',body)
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    while(true){
      const {done,value} = await reader.read()
      buffer += value || ''
      const frames = buffer.split(/\r?\n\r?\n/)
      if(!done) buffer = frames.pop()!
      for(const frame of frames){
        const event = decodeEvent(frame)
        if(!event) continue
        if(event.type === 'error') throw new Error(event.text)
        receive(event)
        if(event.type === 'done') return
      }
      if(done) throw new Error('响应中断，请重新打开该对话查看任务结果。')
    }
  } finally { await reader.cancel().catch(()=>undefined) }
}

/** 将意外错误归一成用户可读的提示。 */
export function describe(err:unknown){
  if(err instanceof TypeError) return '连接失败，请检查网络或服务状态。'
  return err instanceof Error ? err.message : '操作失败，请稍后重试。'
}

