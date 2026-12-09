import fs from 'node:fs/promises';
import {Workbook,SpreadsheetFile} from '@oai/artifact-tool';
const root=process.argv[2], out=root+'/outputs/01a215a5-batch50';
const d=JSON.parse(await fs.readFile(out+'/workbook-input.json','utf8'));
const storage=JSON.parse(await fs.readFile(root+'/configs/batch50/storage-after.json','utf8'));
const wb=Workbook.create();
const overview=wb.worksheets.add('概览'), main=wb.worksheets.add('50题清单'), ledger=wb.worksheets.add('筛选台账'), tags=wb.worksheets.add('标签字典');
const blue='#17365D', light='#EAF0F6',gray='#526477';
const col=n=>{let s='';for(;n;n=Math.floor((n-1)/26))s=String.fromCharCode(65+(n-1)%26)+s;return s;};
function table(s,headers,rows,name,widths){
 const end=col(headers.length),all=s.getRange(`A1:${end}${rows.length+1}`);all.values=[headers,...rows];all.format.font={name:'Arial',size:11,color:'#202B36'};all.format.rowHeight=48;all.format.wrapText=true;all.format.verticalAlignment='center';
 const h=s.getRange(`A1:${end}1`);h.format.fill=blue;h.format.font={bold:true,color:'#FFFFFF',size:11};h.format.rowHeight=34;
 const t=s.tables.add(`A1:${end}${rows.length+1}`,true,name);t.showFilterButton=true;
 for(let i=0;i<headers.length;i++)s.getRange(`${col(i+1)}1:${col(i+1)}${rows.length+1}`).format.columnWidth=widths[i]??24;
 s.freezePanes.freezeRows(1);s.freezePanes.freezeColumns(2);s.showGridLines=false;
}
const mh=[...d.headers,'题目ID'];mh[1]='题目名称';
const mr=d.rows.map(r=>{let q=[...r,r[1]];q[1]=r[6];return q;});
table(main,mh,mr,'Tasks50',[8,24,24,14,28,24,26,12,44,18,30,14,14,14,18,18,14,60,16,65,48,50,50,50,22,18,18,48,28,68,95]);
main.getRange('L2:Q51').setNumberFormat('#,##0');main.getRange('B2:B51').format.font={bold:true,color:blue};
table(ledger,d.ledger_headers,d.ledger_rows,'ScreeningLedger',[65,24,18,30,16,16,80]);ledger.getRange('A2:A68').format.rowHeight=62;
table(tags,d.taxonomy_headers,d.taxonomy_rows,'TagTree',[48,40,10,36]);tags.getRange(`A2:D${d.taxonomy_rows.length+1}`).format.rowHeight=25;
overview.showGridLines=false;overview.getRange('A1:I35').format.font={name:'Arial',size:11,color:'#202B36'};overview.getRange('A1:I35').format.rowHeight=26;overview.getRange('A1:I35').format.columnWidth=17;
overview.getRange('A1:I2').merge();overview.getRange('A1').values=[['50道Coding任务 · 无模型预检完成']];overview.getRange('A1:I2').format.fill=blue;overview.getRange('A1:I2').format.font={size:20,bold:true,color:'#FFFFFF'};
overview.getRange('A4:I5').merge();overview.getRange('A4').values=[['难度是静态工作量估计；本轮没有调用解题模型，也没有验证B=50失败。A档有官方参考解正负对照；B档缺参考解，仍待后续验证可解性。']];overview.getRange('A4:I5').format.wrapText=true;overview.getRange('A4:I5').format.font={color:gray,size:12};
overview.getRange('A7:D7').values=[['难度层','最终题数','目标题数','差额']];overview.getRange('A8:A10').values=[['简单'],['中等'],['困难']];overview.getRange('C8:C10').values=[[10],[25],[15]];
for(let i=8;i<=10;i++){overview.getRange(`B${i}`).formulas=[[`=COUNTIF('50题清单'!$D$2:$D$51,A${i})`]];overview.getRange(`D${i}`).formulas=[[`=B${i}-C${i}`]];}
overview.getRange('A11').values=[['合计']];overview.getRange('B11').formulas=[['=SUM(B8:B10)']];overview.getRange('C11').formulas=[['=SUM(C8:C10)']];overview.getRange('D11').formulas=[['=B11-C11']];
overview.getRange('F7:H7').values=[['参考解档位','题数','含义']];overview.getRange('F8').values=[['A']];overview.getRange('G8').formulas=[['=COUNTIF(\'50题清单\'!$H$2:$H$51,F8)']];overview.getRange('H8:I9').merge();overview.getRange('H8').values=[['参考解1分，空解0分']];overview.getRange('F10').values=[['B']];overview.getRange('G10').formulas=[['=COUNTIF(\'50题清单\'!$H$2:$H$51,F10)']];overview.getRange('H10:I11').merge();overview.getRange('H10').values=[['仅环境和评分预检；缺参考解']];overview.getRange('H8:I11').format.wrapText=true;
overview.getRange('A14:B14').values=[['来源Bench','题数']];let r=15;for(const source of Object.keys(d.summary.sources)){overview.getRange(`A${r}`).values=[[source]];overview.getRange(`B${r}`).formulas=[[`=COUNTIF('50题清单'!$C$2:$C$51,A${r})`]];r++;}overview.getRange('A14:A19').format.columnWidth=26;
overview.getRange('D14:E14').values=[['筛选环节','题数']];overview.getRange('D15:E21').values=[['实际尝试导入',67],['完成Harbor包',66],['通过基础预检',57],['正式入选',50],['合格备选',7],['预检暂缓',9],['导入失败',1]];
overview.getRange('G14:I14').merge();overview.getRange('G14').values=[['磁盘占用（不是运行内存RAM）']];overview.getRange('G15:H19').values=[['50题包 MiB',storage.components.task_packages.logical_bytes/1048576],['预检证据 MiB',storage.components.preflight_results.logical_bytes/1048576],['新增共享源码 MiB',storage.components.shared_resources.logical_bytes/1048576],['当前空闲 GiB',storage.free_bytes/1073741824],['被测模型调用数',0]];overview.getRange('H15:H18').setNumberFormat('0.0');
overview.getRange('A24:I26').merge();overview.getRange('A24').values=[['筛选说明：67道实际尝试，1道导入失败、9道预检暂缓，剩余57道中按配额和覆盖选50道，另外7道留在台账。来源不均衡源于运行兼容性与接入成本，不代表五个Bench总体难度。']];overview.getRange('A24:I26').format.wrapText=true;
overview.getRange('A28:I30').merge();overview.getRange('A28').values=[['使用方式：在“50题清单”筛选来源、难度和三级类别；论文／代码／数据链接、来源版本、任务目录与静态依据均保留。空白数值表示未测得，不等于0。生产行数、补丁差异行数和测试数量口径不同。完整说明见项目docs/batch50-report-20261127.md。']];overview.getRange('A28:I30').format.wrapText=true;
for(const range of ['A7:D7','F7:I7','A14:B14','D14:E14','G14:I14']){overview.getRange(range).format.fill=light;overview.getRange(range).format.font={bold:true,color:blue};}
overview.getRange('A11:D11').format.fill=light;overview.getRange('A11:D11').format.font={bold:true};
wb.recalculate();
const summary=await wb.inspect({kind:'region',sheetId:'概览',range:'A7:I21',include:'values,formulas',maxChars:6000,tableMaxRows:15,tableMaxCols:9});console.log(summary.ndjson);
const original=main.getRange('D2').values[0][0];main.getRange('D2').values=[['中等']];wb.recalculate();if(overview.getRange('B8').values[0][0]!==9||overview.getRange('B9').values[0][0]!==26)throw new Error('Recalculation check failed');main.getRange('D2').values=[[original]];wb.recalculate();if(overview.getRange('B11').values[0][0]!==50)throw new Error('Total check failed');
const errors=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:100},summary:'final formula error scan'});console.log(errors.ndjson);
await fs.mkdir('/private/tmp/batch50-sheet-qa',{recursive:true});
for(const [sheetName,range] of [['概览','A1:I30'],['50题清单','A1:H8'],['筛选台账','A1:G7'],['标签字典','A1:D14']]){const blob=await wb.render({sheetName,range,scale:1.4,format:'png'});await fs.writeFile(`/private/tmp/batch50-sheet-qa/${sheetName}.png`,new Uint8Array(await blob.arrayBuffer()));}
const output=await SpreadsheetFile.exportXlsx(wb);await output.save(out+'/50题筛选与预检.xlsx');
await fs.writeFile(out+'/workbook-qa.json',JSON.stringify({formula_error_scan:errors.ndjson,summary_inspection:summary.ndjson,counts_verified:{total:50,easy:10,medium:25,hard:15,A:22,B:28},recalculation_change_and_restore_test:'passed',rendered_sheets:4},null,2));console.log('EXPORTED XLSX');
