// Drive the real inline UI with fixture HTTP responses, without billing AWS.
const assert=require('node:assert/strict')
const html=require('node:fs').readFileSync(__dirname+'/index.html','utf8')
const elements={}
const document={getElementById:id=>elements[id]??={
 value:id==='user'?'E01':'',selectedIndex:0,matches:()=>false,
 querySelectorAll:()=>[],replaceChildren(){}}}
const window={addEventListener(){}},location={hash:'#demo'}
function Option(){}
let state={tasks:Array.from({length:5},(_,i)=>'assignment '+i),people:{E01:'Risk',E03:'Identity'},history:[],workspace:{},docs:{},staged:{},configured:true}
let requests=[]
async function fetch(path,options){
 if(path==='/action'){
  const body=JSON.parse(options.body)
  requests.push(body)
  assert.equal(body.op,'run')
  state.active=String(requests.length)
  state.history.unshift({id:state.active,task:body.task,status:'running',arm:'practice',events:[]})
 }
 return {ok:true,json:async()=>state}
}
const tick=()=>new Promise(resolve=>setImmediate(resolve))
const script=html.split('<script>')[1].split('</script>')[0].split('const replayId=')[0]
eval(script+`
;(async()=>{
 const snapshot={...state,draft:{id:'1',sources:['A/note.md'],review:'Check',handbook:'Original'}}
 drawDream(snapshot)
 assert.equal($('dreamText').value,'Original')
 $('dreamText').value='Reviewed'
 drawDream(snapshot)
 assert.equal($('dreamText').value,'Reviewed')
 drawDream({...state,handbook:'<script>unsafe'})
 assert.equal($('reviewDraft').hidden,true)
 assert.ok($('sharedText').innerHTML.includes('&lt;script&gt;'))
 const preview=reviewRequest({kind:'question',user:'E01',payload:{answer:'High risk',feedback_request:'Agree? <script>'}},{task:'Assess',events:[],user:'E01',answer:'High risk'})
 assert.equal(preview.split('High risk').length,2)
 assert.ok(preview.includes('Agree? &lt;script&gt;')&&preview.includes('Send reply')&&!preview.includes('approve'))
 const log=activity({id:'test',events:[{turn:1,response:'<bad>',status:'parse_error',error:'Invalid JSON'},{output:{error:'Invalid JSON'}},{turn:2,response:'{}',status:'action'},{call:{tool:'list'}},{output:['notes']}]},[])
 assert.ok(log.includes('Thinking 1')&&log.includes('&lt;bad&gt;')&&log.includes('Tool response')&&!log.includes('Result'))
 await refresh()
 assert.equal(requests.length,0)
 $('sequence').onclick()
 for(let i=0;i<5;i++){
  await tick()
  assert.equal(requests.length,i+1)
  assert.equal(requests[i].task,state.tasks[i])
  assert.equal(requests[i].user,'E01')
  const r=state.history[0]
  r.pending={user:'E03',kind:'question',message:'Review',ticket:'t'+i}
  await refresh()
  assert.equal(requests.length,i+1)
  assert.ok($('direction').textContent.includes('E03'))
  $('user').value='E03'
  r.pending=null;r.status='complete';state.active=null
  await refresh()
  nextAt=0;await refresh()
 }
 assert.equal(automatic,false)
 assert.equal($('progress').value,5)
 state.history=[];await refresh()
 $('sequence').onclick();await tick()
 state.history[0].status='failed';state.active=null
 await refresh()
 assert.equal(automatic,false)
 console.log('Five simulated submissions, human waits, requester restoration and failure stop passed')
})().catch(e=>{console.error(e);process.exitCode=1})
`)
