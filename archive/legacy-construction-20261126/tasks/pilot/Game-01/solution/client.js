'use strict';
(async()=>{
const {palette,drawings}=await (await fetch('/data')).json();let index=0,color=0,regions=[],map=[],colors=[],history=[];
const canvas=document.querySelector('canvas'),ctx=canvas.getContext('2d'),dialog=document.querySelector('dialog'),hud=document.querySelector('#hud');
function load(i){index=i;const rows=drawings[index].rows,n=rows.length;map=Array.from({length:n},()=>Array(n).fill(-1));regions=[];for(let r=0;r<n;r++)for(let c=0;c<n;c++)if(rows[r][c]==='.'&&map[r][c]<0){const id=regions.length,cells=[],todo=[[r,c]];map[r][c]=id;while(todo.length){const [y,x]=todo.pop();cells.push([y,x]);for(const [a,b]of [[y-1,x],[y+1,x],[y,x-1],[y,x+1]])if(a>=0&&b>=0&&a<n&&b<n&&rows[a][b]==='.'&&map[a][b]<0){map[a][b]=id;todo.push([a,b]);}}regions.push(cells);}colors=regions.map(()=>null);history=[];render();}
function record(){history.push([...colors]);if(history.length>100)history.shift();}
function render(){const n=map.length;canvas.width=canvas.height=n*32;for(let r=0;r<n;r++)for(let c=0;c<n;c++){const id=map[r][c];ctx.fillStyle=id<0?'#000000':colors[id]??'#FFFFFF';ctx.fillRect(c*32,r*32,32,32);}hud.textContent=`Drawing: ${drawings[index].id} · Color: ${palette[color]} · Filled: ${colors.filter(Boolean).length} / ${regions.length}`;
 const host=document.querySelector('.palette');host.replaceChildren();palette.forEach((hex,i)=>{const b=document.createElement('button');b.textContent=String(i+1);b.setAttribute('aria-label',`Color ${i+1}`);b.setAttribute('aria-pressed',String(i===color));b.style.background=hex;b.onclick=()=>{if(dialog.open)return;color=i;render();};host.append(b);});
 const catalog=document.querySelector('#drawings');catalog.replaceChildren();drawings.forEach((drawing,i)=>{const b=document.createElement('button');b.textContent=drawing.title;b.setAttribute('aria-label',`Drawing ${drawing.id}`);b.setAttribute('aria-pressed',String(i===index));b.onclick=()=>{if(!dialog.open&&i!==index)load(i);};catalog.append(b);});document.querySelector('#undo').disabled=!history.length;
}
canvas.addEventListener('click',e=>{if(dialog.open)return;const box=canvas.getBoundingClientRect(),n=map.length,c=Math.floor((e.clientX-box.left)*n/box.width),r=Math.floor((e.clientY-box.top)*n/box.height);if(r<0||c<0||r>=n||c>=n)return;const id=map[r][c];if(id<0||colors[id]===palette[color])return;record();colors[id]=palette[color];render();});
function clearRequest(){if(!dialog.open)dialog.showModal();}
document.querySelector('#clear').onclick=clearRequest;document.querySelector('#cancel').onclick=()=>dialog.close();document.querySelector('#confirm').onclick=()=>{if(colors.some(Boolean)){record();colors.fill(null);}dialog.close();render();};
document.querySelector('#undo').onclick=()=>{if(!dialog.open&&history.length){colors=history.pop();render();}};
window.addEventListener('keydown',e=>{if(dialog.open){if(e.key==='Enter')e.preventDefault();if(e.key==='Escape'){e.preventDefault();dialog.close();}return;}if(e.repeat)return;if(/^[1-8]$/.test(e.key)){e.preventDefault();color=Number(e.key)-1;render();}else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();load((index+(e.key==='ArrowRight'?1:drawings.length-1))%drawings.length);}else if(e.key.toLowerCase()==='c'){e.preventDefault();clearRequest();}});
load(0);
})();
