/** 登录与创建工作区。通过 api.ts 写入认证 Cookie，由主入口调用。 */
import { useState, type FormEvent } from 'react'
import { ArrowRight, Eye, EyeOff } from 'lucide-react'
import { api, describe, type Person } from './api'

/** 提交注册或登录表单，成功后由 App 切到主工作区。 */
export function Access({login}:{login:(p:Person)=>void}){
  const [signup,change] = useState(false)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  /** 表单提交成功后交给根组件保存当前身份。 */
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault()
    setBusy(true)
    setError('')
    const body = Object.fromEntries(new FormData(event.currentTarget))
    try { login(await api<Person>(signup?'/auth/register':'/auth/login','POST',body)) }
    catch(e){ setError(describe(e)) }
    finally{ setBusy(false) }
  }
  return <main className="access">
    <div className="map"><div className="logo"><img src="/mark.svg" alt=""/> Dealer Atlas</div>
      <p>多市场渠道分析</p><h1>看清每个市场的<br/>网点分布与变化。</h1>
      <img className="atlas" alt="" src="/atlas.svg"/>
      <small>Dealer Atlas　/　经销商数据工作区</small></div>
    <form className="auth" onSubmit={submit}>
      <h2>{signup?'创建账户':'登录工作区'}</h2>
      <p>{signup?'创建独立空间，保存分析记录和偏好。':'继续你的渠道查询与分析。'}</p>
      <Fields key={String(signup)} signup={signup}/>
      <p className="error" role="alert">{error}</p>
      <button className="primary" disabled={busy}>{busy?'请稍候…':signup?'注册并进入':'登录'}<ArrowRight size={18}/></button>
      <button className="switch" type="button" disabled={busy} onClick={()=>{change(!signup);setError('')}}>
        {signup?'已有账户？返回登录':'首次使用？创建账户'}</button>
    </form>
  </main>
}

/** 切换认证方式时清空旧值，交给浏览器密码管理器处理填充。 */
function Fields({signup}:{signup:boolean}){
  const [reveal,show] = useState(false)
  return <>
    {signup&&<label>姓名<input name="name" required maxLength={60} autoComplete="name" placeholder="如何称呼你"/></label>}
    <label>邮箱<input type="email" name="email" autoComplete="username" required placeholder="name@example.com"/></label>
    <div><label htmlFor="pwd">密码</label><div className="password">
      <input id="pwd" name="password" type={reveal?'text':'password'} autoComplete={signup?'new-password':'current-password'}
        minLength={signup?10:1} maxLength={128} required placeholder={signup?'请使用 10 至 128 个字符':'输入密码'}/>
      <button type="button" aria-label={reveal?'隐藏密码':'显示密码'} onClick={()=>show(!reveal)}>{reveal?<EyeOff/>:<Eye/>}</button>
    </div></div>
  </>
}
