/** 入口负责恢复登录，依据同源 /me 响应切换页面。由 Vite 加载。 */
import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, ApiError, describe, type Person } from './api'
import { Access } from './Access'
import { Workspace } from './Workspace'
import './styles.css'

/** 检查凭据，不向浏览器存储任何密码或聊天内容。 */
function App(){
  const [me,setMe] = useState<Person|null>()
  const [failure,setFailure] = useState('')
  useEffect(()=>{
    const reset = ()=>setMe(null)
    window.addEventListener('atlas:expired',reset)
    api<Person>('/me').then(setMe).catch(e=>{
      if(e instanceof ApiError && e.status===401) return reset()
      setFailure(describe(e))
    })
    return ()=>window.removeEventListener('atlas:expired',reset)
  },[])
  if(failure) return <main className="center" role="alert">{failure}<button onClick={()=>location.reload()}>重新连接</button></main>
  if(me===undefined) return <main className="center" role="status">正在连接 Dealer Atlas…</main>
  return me ? <Workspace me={me} update={setMe}/> : <Access login={setMe}/>
}

createRoot(document.getElementById('root')!).render(<App/>)

