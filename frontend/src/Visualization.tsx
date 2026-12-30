/** 使用 ECharts 按需绘图，同时保留可读表格和原始 Excel 导出。由 Answer 懒加载。 */
import { useEffect, useRef, useState } from 'react'
import { use, init } from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { Download } from 'lucide-react'
import type { ChartMode, Grid } from './api'

use([BarChart,LineChart,GridComponent,TooltipComponent,LegendComponent,CanvasRenderer])

/** 只把维度加数值列的短表转为图表，长表与地址类明细保留原样。 */
function plottable(t:Grid){
  const units=t.columns.slice(1).map(name=>/%|占比|比例|pct|percent|ratio|rate|share/i.test(name))
  if(new Set(units).size>1)return false
  return t.columns.length>=2 && t.rows.length>0 && t.rows.length<=50 &&
    t.rows.every(row=>row.slice(1).every(v=>typeof v==='number'))
}

/** 在窗口尺寸变化时重新布局，切换会话或视图时销毁图实例。 */
function Plot({table,kind}:{table:Grid;kind:ChartMode}){
  const box = useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const chart=init(box.current!)
    chart.setOption({
      color:['#007960','#d48040','#42678c','#955b65'], animation:false,
      tooltip:{trigger:'axis',renderMode:'richText'},legend:{bottom:0},
      grid:{top:16,left:12,right:20,bottom:48,containLabel:true},
      xAxis:{type:'category',data:table.rows.map(row=>String(row[0])),axisLabel:{rotate:table.rows.length>6?32:0}},
      yAxis:{type:'value'},
      series:table.columns.slice(1).map((name,i)=>({name,type:kind,barMaxWidth:36,
        data:table.rows.map(row=>row[i+1])})),
    })
    const watch=new ResizeObserver(()=>chart.resize())
    watch.observe(box.current!)
    return ()=>{watch.disconnect();chart.dispose()}
  },[table,kind])
  return <div ref={box} className="plot" role="img" aria-label={table.columns.join('、')+' 的图表，可切换数据表查看明细'}/>
}

/** 由用户偏好决定默认视图，允许按消息切换。 */
export default function Visualization({table,id,mode}:{table:Grid;id:string;mode:ChartMode}){
  const [override,choose]=useState<ChartMode>()
  const view=plottable(table)?override??(!mode||mode==='auto'?'bar':mode):'table'
  return <div className="viz">
    <div className="row modes">
      {plottable(table)&&(['table','bar','line'] as const).map((key,i)=><button key={key} onClick={()=>choose(key)}
        aria-pressed={key===view}>{['表格','柱状图','折线图'][i]}</button>)}
      <a href={'/api/messages/'+id+'/export.xlsx'} download><Download/> Excel</a>
    </div>
    {view!=='table'?<Plot table={table} kind={view}/>:<div className="table" tabIndex={0}>
      <table><thead><tr>{table.columns.map((name,i)=><th key={i} scope="col">{name}</th>)}</tr></thead>
      <tbody>{table.rows.map((row,i)=><tr key={i}>{row.map((cell,j)=><td key={j}>{cell??'—'}</td>)}</tr>)}</tbody></table>
    </div>}
  </div>
}

