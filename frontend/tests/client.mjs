/** 浏览器回归测试。Vite 在本机临时端口提供编译产物和内存接口，不连接数据库。由 npm run check 调用。 */
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { preview } from 'vite'

const me={name:'李晓',id:'u1',email:'demo@example.org',role:'owner',markets:['DE','FR'],brands:['BYD','MG'],mode:'demo',preferences:{chart:'auto'}}
const conversation={id:'c1',title:'柏林渠道'}
const messages=[],documents=[],memories=[]
let signedIn=false,created=false,vote=0,stop,polls=0
const table={columns:['城市','网点'],rows:[['柏林',9],['慕尼黑',4]]}

/** 接口仅在本进程存储假数据，支持刷新恢复、取消与审批。 */
function dispatch(path,method,data){
  if(path==='/auth/register'||path==='/auth/login'){signedIn=true;return me}
  if(path==='/auth/logout'){signedIn=false;return {}}
  if(path==='/me')return signedIn?me:null
  if(path==='/preferences'){me.preferences=data;return me}
  if(path==='/conversations'&&method==='POST'){created=true;return conversation}
  if(path==='/conversations')return created?[conversation]:[]
  if(path==='/conversations/c1/messages')return messages
  if(path==='/runs/after-refresh'){
    if(++polls===1)return {status:'running'}
    delete conversation.active_run
    messages.push({id:'restored',role:'assistant',content:'已恢复上次结果',result:{run_id:'after-refresh',status:'ok'}})
    return {status:'ok'}
  }
  if(path==='/runs/r1/cancel'){stop();return {}}
  if(path==='/documents'){
    if(method==='POST')documents.push({id:'d1',name:'example.md',chunks:2})
    return documents
  }
  if(path==='/memories'){
    if(method==='POST')memories.push({id:'m1',text:data.text})
    return memories
  }
  if(path.endsWith('/feedback')){vote=data.rating;return {}}
  if(path==='/reports')return [{id:'r1',title:'渠道报告',conversation_id:'c1'}]
  throw new Error('Unexpected request '+method+' '+path)
}

/** 特意在中文字节之间切断事件，并保留一条待取消的长连接。 */
async function send(res,data){
  if(data.message)messages.push({role:'user',id:'q'+messages.length,content:data.message})
  res.setHeader('Content-Type','text/event-stream')
  res.write('data: {"type":"start","run_id":"r1"}\r\n\r\n')
  const chunk=Buffer.from('data: {"type":"step","text":"准备查询"}\n\n')
  const at=chunk.indexOf('准')+1
  res.write(chunk.subarray(0,at))
  const cancel=data.message==='停止测试'
  if(cancel)await new Promise(resolve=>{stop=resolve})
  res.write(chunk.subarray(at))
  res.write('data: {"type":"delta","text":"已完成"}\n\n')
  const status=cancel?'cancelled':data.message==='确认测试'?'approval':'ok'
  const result={status,run_id:'r1',steps:['校验'],chart:'bar',table:status==='ok'?table:null}
  if(data.approved)result.table={columns:['城市','网点','占比 (%)'],rows:[['柏林',9,42]]}
  const message={role:'assistant',id:'a'+messages.length,result,content:cancel?'已停止':data.approved?'已批准':'分析结束'}
  messages.push(message)
  res.end('data: '+JSON.stringify({type:'done',message})+'\n\n')
}

/** 由测试专用中间件处理所有 /api 请求。 */
async function mock(req,res){
  const path=req.url.split('?')[0]
  let raw=''
  for await(const part of req)raw+=part
  const data=raw.startsWith('{')?JSON.parse(raw):{}
  if(path==='/chat'||path.endsWith('/resume'))return send(res,data)
  const value=dispatch(path,req.method,data)
  res.setHeader('Content-Type','application/json')
  res.statusCode=value?200:401
  res.end(JSON.stringify(value||{detail:'请登录'}))
}

/** 在常用宽度下确认没有整页横向滚动。 */
async function widths(page,state){
  for(const width of [320,390,768,960,1440]){
    await page.setViewportSize({width,height:860})
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,state+' overflow '+width)
    if(width===390&&process.env.SCREENSHOTS)await page.screenshot({path:'test-results/mobile-'+state+'.png'})
  }
  if(process.env.SCREENSHOTS)await page.screenshot({path:'test-results/'+state+'.png'})
}

/** 发送一句话，等待按钮切回可用状态再执行下一步。 */
async function ask(page,text){
  await page.getByLabel('输入问题').fill(text)
  await page.getByRole('button',{name:'发送',exact:true}).click()
}

/** 注册、图表切换、反馈、刷新恢复、停止、审批。 */
async function chat(page,button){
  await widths(page,'auth')
  await button('首次使用？创建账户')
  await page.getByLabel('姓名').fill(me.name)
  await page.getByLabel('邮箱').fill(me.email)
  await page.getByLabel('密码',{exact:true}).fill('demo-pass-123')
  await button('注册并进入')
  await page.locator('.intro').waitFor()
  await widths(page,'welcome')
  await ask(page,'按城市查询德国比亚迪网点数量')
  await page.locator('canvas').waitFor()
  await widths(page,'answer')
  await button('折线图')
  await button('表格')
  await page.getByRole('cell',{name:'柏林'}).waitFor()
  await button('有帮助')
  await page.getByText('已提交反馈').waitFor()
  assert.equal(vote,1)
  conversation.active_run='after-refresh'
  await page.reload()
  await page.getByText('已恢复上次结果').waitFor()
  await page.locator('canvas').waitFor()
  await ask(page,'停止测试')
  await button('停止生成')
  await page.getByText('已停止').waitFor()
  await ask(page,'确认测试')
  await button('确认执行')
  await page.getByText('已批准').waitFor()
  await page.locator('article').last().locator('table').waitFor()
  assert.equal(await page.locator('article').last().locator('canvas').count(),0)
}

/** 资料管理、报告下载地址、偏好保存、移动端导航和退出登录。 */
async function resources(page,button){
  await button('知识库')
  await page.locator('input[type=file]').setInputFiles({name:'example.md',mimeType:'text/markdown',buffer:Buffer.from('# 示例')})
  await button('上传并索引')
  await page.getByText('example.md').waitFor()
  await button('长期记忆')
  await page.locator('.panel textarea').fill('关注意大利')
  await button('保存记忆')
  await page.locator('.entries').getByText('关注意大利').waitFor()
  await page.getByRole('dialog').getByRole('button',{name:'我的报告'}).click()
  await page.locator('.entries a[href="/api/reports/r1.xlsx"]').waitFor()
  await page.getByRole('dialog').getByRole('button',{name:'个人设置'}).click()
  await page.getByLabel('BYD').check()
  await page.getByLabel('图表偏好').selectOption('line')
  await button('保存偏好')
  await page.getByText('偏好已保存').waitFor()
  assert.deepEqual(me.preferences,{brands:['BYD'],chart:'line'})
  await button('关闭')
  await page.setViewportSize({width:375,height:812})
  await button('菜单')
  await button('个人设置')
  await button('退出登录')
  await page.getByText('登录工作区').waitFor()
}

/** 针对生产构建运行 Chrome，无系统 Chrome 时可指定其他已安装的 Chromium 浏览器。 */
async function run(){
  const server=await preview({configFile:false,preview:{host:'127.0.0.1',port:0},
    plugins:[{name:'mock',configurePreviewServer(s){s.middlewares.use('/api',mock)}}]})
  let browser
  try{
    browser=await chromium.launch({channel:process.env.CHANNEL||'chrome'})
    const page=await browser.newPage()
    const errors=[]
    page.on('pageerror',err=>errors.push(err.message))
    page.setDefaultTimeout(8000)
    await page.goto('http://127.0.0.1:'+server.httpServer.address().port)
    const button=name=>page.getByRole('button',{name,exact:true}).click()
    await chat(page,button)
    await resources(page,button)
    assert.deepEqual(errors,[])
    console.log('Browser checks passed · login, SSE, chart, restore, cancel, approve, feedback, knowledge, reports, mobile')
  } finally {
    await browser?.close()
    await server.close()
  }
}
await run()
