/** 仅供已初始化的 V5 合成实例。每次创建独立测试账号，端到端验证浏览器和后端。 */
import { randomUUID } from 'node:crypto'
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'

const browser=await chromium.launch({channel:process.env.CHANNEL||'chrome'})
const page=await browser.newPage()
page.setDefaultTimeout(20000)
const errors=[]
page.on('pageerror',err=>errors.push(err.message))
page.on('response',resp=>{if(resp.status()>=400&&!resp.url().endsWith('/me'))errors.push(resp.status()+' '+resp.url())})
const id=randomUUID()
const email='atlas-test-'+id+'@example.org'
const password=randomUUID()

/** 使用界面上唯一的指定名称操作。 */
async function click(name){
  await page.getByRole('button',{name,exact:true}).click()
}

/** 在 8115 同源页面注册一个随机账号。 */
async function join(){
  await page.goto('http://127.0.0.1:8115/')
  await click('首次使用？创建账户')
  await page.getByLabel('姓名').fill('渠道测试')
  await page.getByLabel('邮箱').fill(email)
  await page.getByLabel('密码',{exact:true}).fill(password)
  await click('注册并进入')
  await page.locator('.intro').waitFor()
  assert.match(await page.locator('.flag').innerText(),/规则模式/)
}

/** 等待最后一条回答及完整的消息重载，再检查业务状态。 */
async function ask(text,status='ok'){
  const input=page.getByLabel('输入问题')
  await input.fill(text)
  const result=page.waitForResponse(r=>r.url().endsWith('/messages'))
  await click('发送')
  const records=await (await result).json()
  const message=records.at(-1)
  assert.equal(message.role,'assistant')
  const answer=message.result
  console.log(text,answer.route,answer.status,answer.run_id,answer.steps)
  assert.equal(answer.status,status)
  return answer
}

/** 真实的标准查询、知识库解释、增量条件、图表和动态 SQL。 */
async function queries(){
  const first=await ask('德国比亚迪有多少家？统计口径是什么？')
  assert.equal(first.route,'hybrid')
  assert.ok(first.sources?.length)
  await click('有帮助')
  await page.getByText('已提交反馈').waitFor()
  await page.reload()
  await page.locator('article').waitFor()
  const berlin=await ask('只看柏林呢？')
  assert.ok(first.count>=berlin.count)
  await ask('那法国呢？')
  const trend=await ask('意大利比亚迪近三个月的网点数量变化')
  assert.equal(trend.table.rows.length,3)
  await page.locator('article').last().locator('canvas').waitFor()
  const complex=await ask('意大利网点超过5家且售后占比低于50%的城市，按网点数量降序')
  assert.equal(complex.route,'sql_analysis')
}

/** 刷新待审批的报告，核对下载内容和历史入口。 */
async function report(){
  await click('新建对话')
  await ask('分析德国、法国、意大利比亚迪与名爵的渠道布局，生成报告','approval')
  await page.reload()
  await click('确认执行')
  await page.locator('article .downloads').waitFor()
  await click('我的报告')
  for(const ext of ['md','xlsx']){
    const downloading=page.waitForEvent('download')
    await page.locator('.panel .entries a[href$=".'+ext+'"]').click()
    const file=await downloading
    assert.equal(await file.failure(),null)
    assert.ok(file.suggestedFilename().endsWith('.'+ext))
  }
  await click('关闭')
}

/** 上传一段无敏感信息的 Markdown，确认个人记忆独立保存。 */
async function knowledge(){
  await click('知识库')
  await page.locator('input[type=file]').setInputFiles({name:'example.md',mimeType:'text/markdown',
    buffer:Buffer.from('# 网点复核\n渠道测试时每周一复核当前市场网点。')})
  await click('上传并索引')
  await page.getByText('example.md').waitFor()
  await click('长期记忆')
  await page.locator('.panel textarea').fill('关注意大利的渠道变化')
  await click('保存记忆')
  await page.locator('.entries').getByText('关注意大利的渠道变化').waitFor()
  await click('关闭')
  await click('个人设置')
  await click('退出登录')
  await page.getByText('登录工作区').waitFor()
  await page.getByLabel('邮箱').fill(email)
  await page.getByLabel('密码',{exact:true}).fill(password)
  await click('登录')
  await page.locator('article .downloads').waitFor()
  await click('个人设置')
  await click('退出登录')
}

try{
  await join()
  await queries()
  await report()
  await knowledge()
  assert.deepEqual(errors,[])
  console.log('V5 browser → real local API checks passed')
}catch(error){
  console.error(errors,await page.locator('[role=alert]').allTextContents())
  throw error
}finally{await browser.close()}
