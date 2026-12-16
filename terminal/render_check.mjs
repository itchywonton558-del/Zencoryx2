/* Offline browser-like rendering of all 12 terminal pages, with jsdom. */
import {readFileSync,readdirSync} from 'node:fs';
import {join,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),{JSDOM}=require('/tmp/sitetest/node_modules/jsdom');
const root=dirname(fileURLToPath(import.meta.url));
const pages=readdirSync(root).filter(p=>p.endsWith('.html')).sort();
const expected={index:'overview-metrics',markets:'market-table',projections:'projection-table',strategies:'strategy-table',picks:'picks-gates',portfolio:'trade-table',injuries:'injury-table',data:'game-table',review:'review-table',suggestions:'suggestions-table',questions:'questions-table',connections:'connections-table'};
let failures=0;
for(const page of pages){const html=readFileSync(join(root,page),'utf8').replace(/<script[^>]*src="app.js"[^>]*><\/script>/,'');const dom=new JSDOM(html,{url:'https://example.test/'+page,runScripts:'outside-only',pretendToBeVisual:true});const w=dom.window,errors=[];w.addEventListener('error',e=>errors.push(e.message));w.fetch=async url=>{const path=String(url);if(path.startsWith('https://'))return {ok:false,status:403,json:async()=>({})};try{return {ok:true,status:200,json:async()=>JSON.parse(readFileSync(join(root,path),'utf8'))};}catch{return {ok:false,status:404,json:async()=>({})};}};w.eval(readFileSync(join(root,'app.js'),'utf8'));await new Promise(r=>setTimeout(r,90));const id=expected[page.replace('.html','')],el=w.document.getElementById(id);const output=el?.innerHTML||'';if(errors.length||!el||output.length<60||output.includes('undefined')){failures++;console.log(`FAIL ${page}: ${errors.join(' | ')} content=${output.length}`);}else console.log(`ok ${page}: ${output.length} chars`);w.close();}
if(pages.length!==12){failures++;console.log(`FAIL expected 12 pages, got ${pages.length}`);}console.log(failures?`${failures} render failures`:'All terminal pages rendered');process.exit(failures?1:0);
