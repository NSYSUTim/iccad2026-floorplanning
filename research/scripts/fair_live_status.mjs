// Lightweight observation only; never imported by a timed solver.
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const out=path.join(root,'results','fair_comparison');
const labels={ours_C:'本方法 C',ours_D_full:'C＋線長精修',
 trinity_LP_100:'Trinity 小模型＋LP（100 步）',trinity_LP_400:'Trinity 小模型＋LP（400 步）',
 astra_default:'Astra（1 起點）',astra_starts4:'Astra（4 起點）',opc_QA:'OPC＋QA',
 alpha_100_QA:'Alpha＋QA（100 步）',alpha_400_QA:'Alpha＋QA（400 步）',
 parsac_20k:'CA-SA 移植（20k 步）',parsac_100k:'CA-SA 移植（100k 步）'};

export async function acceptedRuns(){
 const names=await fs.readdir(path.join(out,'runs')),rows=[];
 for(const name of names){
  try{
   const folder=path.join(out,'runs',name);
   const a=JSON.parse(await fs.readFile(path.join(folder,'acceptance.json'),'utf8'));
   if(a.resource_ok&&a.returncode===0){
    const s=JSON.parse(await fs.readFile(path.join(folder,'summary.json'),'utf8'));
    rows.push({run:name,method:s.method,repeat:s.repeat,score:s.total_score,seconds:s.total_solve_seconds,qa:s.qa_feasible});
   }
  }catch(e){if(e.code!=='ENOENT'&&!(e instanceof SyntaxError))throw e;}
 }
 return rows;
}

export async function progress(name){
 try{
  const lines=(await fs.readFile(path.join(out,'runs',name,'cases.jsonl'),'utf8')).trim().split('\n');
  const rows=[];
  for(let i=0;i<lines.length;i++){
   if(!lines[i])continue;
   try{rows.push(JSON.parse(lines[i]));}catch(e){if(i!==lines.length-1)throw e;}
  }
  return {run:name,completed:rows.length,last_block_count:rows.at(-1)?.block_count,
   errors:rows.filter(r=>r.error).length,
   solve_seconds_completed:Math.round(rows.reduce((s,r)=>s+r.runtime_seconds,0)*100)/100};
 }catch(e){if(e.code==='ENOENT')return {run:name,phase:'initializing'};throw e;}
}

export async function writeProgressReport(){
 const rows=await acceptedRuns();
 try{await fs.access(path.join(out,'analysis.json'));return {accepted:rows.length,final_analysis_exists:true};}
 catch(e){if(e.code!=='ENOENT')throw e;}
 const protocol=JSON.parse(await fs.readFile(path.join(out,'PROTOCOL.json'),'utf8'));
 const expected=protocol.repeats*protocol.configs.length;
 const stamp=new Intl.DateTimeFormat('zh-TW',{timeZone:'Asia/Taipei',dateStyle:'medium',timeStyle:'medium'}).format(new Date());
 const lines=['# 量測進行中：原公開 100 題的資源控制比較','',
  `更新：${stamp}（Asia/Taipei）。已完成 ${rows.length}／${expected} 組有效量測。每列是一輪完整 100 題，尚未彙整三輪中位數。`,'',
  '同一 Linux 環境、同一邏輯核心、原生運算池及工作者均為 1，依序執行。品質為官方公式 R=1；求解時間含生成、搜尋、合法化與 QA 修補。初始化及外部評分另列。','',
  '| 設定／輪次（連結至原始紀錄） | 成本（R=1） | 100 題求解秒數 | 合法且非負 |',
  '| --- | ---: | ---: | ---: |'];
 for(const row of rows){
  const label=`${labels[row.method]??row.method}，第 ${row.repeat+1} 輪`;
  lines.push(`| [${label}](runs/${row.run}/summary.json) | ${row.score.toFixed(9)} | ${row.seconds.toFixed(2)} | ${row.qa}/100 |`);
 }
 lines.push('','只列通過事先凍結負載條件的執行；超標紀錄保留並以相同設定與種子重跑。排除條件不依品質決定。全部完成後，本頁將由最終分析取代。','',
  '[凍結協定](PROTOCOL.json) · [方法選擇與計時說明](../../docs/FAIR_COMPARISON_PROTOCOL.md) · [執行紀錄](progress.jsonl)');
 await fs.writeFile(path.join(out,'REPORT.md'),lines.join('\n')+'\n','utf8');
 return {accepted:rows.length,report_updated:true};
}
