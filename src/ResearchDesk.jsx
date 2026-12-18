import React,{useEffect,useRef,useState} from "react";
import { ArrowRight, BookOpen, Check, ChevronRight, CircleAlert, Clock3, Copy, Download, FileSearch, History, Loader2, Plus, Quote, ScanLine, Send, ShieldCheck, Square, Trash2, X } from "lucide-react";
import { api,brief,label,post,saveFile,streamAnswer } from "./client";
import { PaperPicker } from "./PaperPicker";

const states={
  hybrid:"混合检索",keyword:"关键词检索",keyword_fallback:"关键词回退",representative:"摘要选段",
  extractive:"仅有原文",citation_rejected:"结论已撤回",no_evidence:"未命中",insufficient:"证据不足",
  partial:"部分通过",bibliography:"原始书目",byline:"首页署名",
};
const verdicts={
  wrong_paper:"引用错配",overclaim:"表述过强",anchored:"编号与数值已核对",supported:"原句匹配 · 模型支持",contradicted:"复核矛盾",invalid:"编号无效",mismatch:"数值不符",abstain:"保留意见",uncited:"未引用",uncertain:"证据不充分",
};
const actions={extract:"单篇核对",decompose:"问题拆分",compare:"逐篇对照",plan:"任务规划",guard:"结果校验",memory:"追问",search:"检索",repair:"补查",graph:"图谱",arxiv:"外部检索",coverage:"覆盖检查",synthesize:"综合",review:"语义复核",verify:"逐句核查",bibliography:"参考书目",model:"模型服务"};
const examples=[
 ["作者机构","列出本文所有作者及机构，不能确定的单位请明确标出。",["1706.03762v1"]],
 ["实验条件","Transformer 的 base 和 big 模型各用多少块 GPU、什么型号，分别训练了多久？",["1706.03762v1"]],
 ["跨文比较","对照这两篇论文，BERT 继承了 Transformer 的什么编码器结构？它如何学习双向上下文？",["1706.03762v1","1810.04805"]],
 ["模型演进","分别查找 GPT-1、GPT-2、GPT-3 报告的 context window 上下文长度和最大模型参数量，缺少的数字请标明。",["gpt-1","gpt-2","2005.14165"]],
 ["优化设置","论文中的 Adam 优化器，β1 和 β2 分别如何设置？",["1706.03762v1"]],
 ["追溯书目","请给出参考文献 [11] 的完整书目信息。",["1706.03762v1"]],
 ["核查假设","文中有没有报告使用 NVIDIA H100 训练时的每小时电费？",["1706.03762v1"]],
];

function Trace({steps,live=false}){
  return <ol className="run-trace">{steps.map((s,i)=>{
    const running=live&&s.status==="running"&&i===steps.length-1;
    return <li className={s.status==="warning"?"caution":""} key={i}>
      {running?<Loader2 size={15} className="spin"/>:s.status==="warning"?<CircleAlert size={15}/>:<Check size={15}/>}
      <b>{actions[s.tool]||s.tool}</b><p>{s.detail}</p><time>{(s.elapsed_ms/1000).toFixed(1)} s</time>
    </li>
  })}</ol>
}

function Inline({text,sources,onSelect}){
  return text.split(/(\[\d+\])/g).map((part,i)=>{
    const idx=/^\[(\d+)\]$/.exec(part);
    return idx&&sources[Number(idx[1])-1]?<button key={i} className="cite-id" onClick={()=>onSelect(Number(idx[1])-1)} title="查看对应原文">{idx[1]}</button>:<React.Fragment key={i}>{part.replaceAll("**","")}</React.Fragment>
  })
}

function exportRun(item){
  const lines=["# "+item.question,"",item.answer||"仅检索原文","","## 证据与定位"];
  item.sources.forEach((s,i)=>lines.push("","### ["+(i+1)+"] "+label(s)+" · PDF 第 "+s.page+" 页",
    "","> "+s.text.replace(/\n/g,"\n> "),"","文件 SHA-256 "+s.sha256,"段落序号 "+(s.ordinal+1)+" · PDF 坐标 "+JSON.stringify(s.bbox)));
  lines.push("","## 核验情况");
  for(const c of item.claims||[]) lines.push("- "+verdicts[c.status]+" · "+(c.claim||c.reason)+(c.quote?"\n  > "+c.quote:""));
  lines.push("","## 执行记录","",...(item.trace||[]).map(t=>"- "+t.tool+" · "+t.detail));
  if(item.audit) lines.push("","提示模板 "+item.audit.version+" · "+item.audit.system_sha256);
  saveFile("知研-研究记录.md",lines.join("\n"),"text/markdown;charset=utf-8");
}

function EvidenceRail({item,index,setIndex,openSource}){
  const sources=item?.sources||[];
  const current=sources[index];
  const claim=item?.claims?.find(c=>c.quote_ref===index+1&&c.quote);
  const [copied,setCopied]=useState(false);
  const [preview,setPreview]=useState(true);
  useEffect(()=>{setPreview(true);setCopied(false)},[current?.id]);
  if(!current)return <aside className="evidence-rail empty-rail">
    <div className="eyeline"><ScanLine size={17}/> 原文证据</div>
    <div className="rail-blank"><Quote size={29}/><h3>核对每个出处</h3><p>提交问题后，在这里逐条查看原文、页码和命中位置。编号与本次回答对应。</p></div>
  </aside>
  const quote=claim?.quote;
  return <aside className="evidence-rail">
    <div className="rail-head"><b><ScanLine size={17}/> 原文证据</b><span>{index+1} / {sources.length}</span></div>
    <div className="source-dots">{sources.map((s,i)=><button key={s.id+"-"+i} onClick={()=>setIndex(i)} className={index===i?"chosen":""} title={s.title+" 第 "+s.page+" 页"}>{i+1}</button>)}</div>
    <h3>{label(current)}</h3>
    <p className="s-meta">PDF 第 {current.page} 页 · 段落 {current.ordinal+1}</p>
    {current.archived?<p className="soft-warn">文献已移除或重建索引，只显示保存的摘录。</p>:
      <button className="crop-preview" onClick={()=>openSource(current)} title="在完整页面中查看">
        {preview&&<img key={current.id} onError={()=>setPreview(false)} src={"/api/passages/"+current.id+"/crop"} alt={"第 "+current.page+" 页原文位置"}/>}
        <span><BookOpen size={15}/>打开完整原文<ArrowRight size={14}/></span>
      </button>}
    {quote&&<div className="exact-quote"><span><ShieldCheck size={15}/> 原句匹配</span><blockquote>{quote}</blockquote></div>}
    <details open={!quote} key={current.id}><summary>查看完整段落</summary><p className="evidence-text">{current.text}</p></details>
    <div className="signal-row">
      {current.signals?.bm25!==undefined&&<span>BM25 命中</span>}
      {current.signals?.cosine!==undefined&&<span>余弦相似度 {current.signals.cosine.toFixed(3)}</span>}
      {current.kind==="ocr"&&<span>OCR 识别</span>}
    </div>
    <button className="text-button" onClick={async()=>{try{await navigator.clipboard.writeText(current.text+"\n"+label(current)+", p."+current.page);setCopied(true);setTimeout(()=>setCopied(false),1800)}catch{setCopied(false)}}}><Copy size={14}/>{copied?"已复制":"复制原文与出处"}</button>
  </aside>
}

function restore(){
  try { return JSON.parse(sessionStorage.getItem("open-research")||"null") } catch{return null}
}
export function ResearchDesk({ready,notify,openSource,seed,consumeSeed}){
  const [item,setItem]=useState(null),[history,setHistory]=useState([]),[scope,setScope]=useState([]),
    [question,setQuestion]=useState(""),[mode,setMode]=useState("agent"),[network,setNetwork]=useState(false),
    [work,setWork]=useState(null),[index,setIndex]=useState(0),[showHistory,setShowHistory]=useState(false);
  const canceller=useRef(),input=useRef(),rail=useRef();
  const refresh=()=>api("/runs").then(setHistory).catch(e=>notify(e.message,true));
  async function load(id){
    try{
      const r=await api("/runs/"+id);
      setItem(r);setScope(r.scope||[]);setIndex(0);setShowHistory(false);
      sessionStorage.setItem("open-research",JSON.stringify(id));
    }catch{sessionStorage.removeItem("open-research")}
  }
  useEffect(()=>{
    refresh();
    if(seed){
      setScope(seed.docs||[]);setQuestion(seed.query||"");consumeSeed();
    } else if(restore()) load(restore());
    return ()=>canceller.current?.abort()
  },[]);

  function clear(){
    setItem(null);setQuestion("");setIndex(0);setScope([]);setShowHistory(false);
    sessionStorage.removeItem("open-research");input.current?.focus();
  }
  async function ask(e){
    e.preventDefault();
    const q=question.trim();
    if(!q||work)return;
    const controller=new AbortController();
    canceller.current=controller;
    setWork({steps:[],draft:"",sources:[],question:q});
    setIndex(0);
    try{
      const payload={query:q,doc_ids:scope,agent:mode==="agent",allow_external:mode==="agent"&&network,
        parent:item?.run_id||null};
      const result=mode==="search"?await post("/search",payload):await streamAnswer(payload,controller.signal,ev=>{
        if(controller.signal.aborted)return;
        if(ev.type==="step") setWork(s=>({...s,steps:[...s.steps,ev.step]}));
        if(ev.type==="delta")setWork(s=>({...s,draft:s.draft+ev.text}));
        if(ev.type==="reset")setWork(s=>({...s,draft:""}));
        if(ev.type==="sources")setWork(s=>({...s,sources:ev.sources}));
      });
      if(controller.signal.aborted)return;
      setItem({...result,question:q});
      const first=result.claims?.find(c=>c.quote_ref||c.refs?.length&&c.claim);
      setIndex((first?.quote_ref||first?.refs?.[0]||1)-1);
      if(result.run_id)sessionStorage.setItem("open-research",JSON.stringify(result.run_id));
      else sessionStorage.removeItem("open-research");
      setQuestion("");refresh()
    }catch(err){
      if(err.name!=="AbortError")notify(err.message,true);
    }finally{setWork(null)}
  }
  function select(i){
    setIndex(i);
    if(window.innerWidth<980)rail.current?.scrollIntoView({behavior:"smooth",block:"start"});
  }
  const showed=work||item;
  const chosen=scope.length?ready.filter(p=>scope.includes(p.id)):ready;
  const unavailable=scope.length>chosen.length;
  return <section className="desk">
    <header className="study-heading">
      <div><span className="eyebrow">RESEARCH DESK</span><h1>文献问答</h1></div>
      <div className="desk-actions">
        <button className="button secondary small" disabled={!!work} onClick={()=>setShowHistory(!showHistory)}><History size={16}/>研究记录</button>
        <button className="button primary small" disabled={!!work} onClick={clear}><Plus size={16}/>新问题</button>
      </div>
    </header>
    {showHistory&&<section className="run-history">
      <div><b>最近记录</b><button className="icon-btn" onClick={()=>setShowHistory(false)}><X size={18}/></button></div>
      {!history.length&&<p>还没有保存的问答。</p>}
      {history.map(r=><div key={r.id}><button onClick={()=>load(r.id)}><Clock3 size={15}/><span>{r.question}</span><small>{new Date(r.created_at).toLocaleDateString()}</small></button>
        <button aria-label="删除这条记录" className="icon-btn" onClick={async()=>{if(!window.confirm("删除这条问答记录？"))return;try{await api("/runs/"+r.id,{method:"DELETE"});if(item?.run_id===r.id)clear();refresh()}catch(e){notify(e.message,true)}}}><Trash2 size={15}/></button></div>)}
    </section>}
    <div className="desk-grid">
      <div className="desk-main">
        <form className="ask-box" onSubmit={ask}>
          <PaperPicker docs={ready} value={scope} onChange={setScope} multiple disabled={!!work}/>
          {unavailable&&<small className="soft-warn">部分已选文献不可用，请重新选择范围。</small>}
          <textarea ref={input} aria-label="研究问题" value={question} disabled={!!work} maxLength={2000}
            onChange={e=>setQuestion(e.target.value)} placeholder={item?.run_id?"继续追问，或选择新的文献范围…":"提出一个具体问题，核对实验条件、比较方法或追溯引用…"}
            onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();ask(e)}}}/>
          <div className="ask-actions">
            <select aria-label="研究方式" value={mode} disabled={!!work} onChange={e=>setMode(e.target.value)}>
              <option value="agent">深度核查</option><option value="quick">快速问答</option><option value="search">仅检索原文</option>
            </select>
            {mode==="agent"&&<label title="仅允许将检索词传给 arXiv"><input type="checkbox" checked={network} disabled={!!work} onChange={e=>setNetwork(e.target.checked)}/>允许检索 arXiv</label>}
            {work?<button type="button" className="button secondary small" onClick={()=>canceller.current?.abort()}><Square size={14}/>停止</button>:
              <button className="button primary small" disabled={!question.trim()||!chosen.length||unavailable}><Send size={15}/>{mode==="search"?"检索":"提问"}</button>}
          </div>
        </form>


        {!showed?<div className="desk-examples"><h2>从一个问题开始</h2>
          <p>选择示例可自动匹配库中论文。提交前可修改问题和范围。</p>
          <div>{examples.map(([type,q,ids])=>{
            const matched=ids.map(id=>ready.find(p=>(p.arxiv_id?.startsWith(id)||p.filename?.toLowerCase()===id+'.pdf')&&!/scan|_img/i.test(p.filename))?.id).filter(Boolean);
            const complete=matched.length===ids.length;
            return <button key={q} onClick={()=>{setScope(complete?matched:scope);setQuestion(q);input.current?.focus()}}>
              <small>{type}{complete?" · 已匹配 "+matched.length+" 篇":""}<ArrowRight size={15}/></small><span>{q}</span>
            </button>})}</div>
          {!ready.length&&<p>请先在文献库中导入可检索的文献。</p>}
        </div>:<article className="research-result">
          <div className="run-overline">{work?<><Loader2 size={15} className="spin"/>正在研究</>:<>
            <ShieldCheck size={16}/>{states[item.mode]||"研究结果"} {item.elapsed_ms? " · "+(item.elapsed_ms/1000).toFixed(1)+" 秒":""}
            <button onClick={()=>exportRun(item)}><Download size={14}/>导出记录</button></>}</div>
          <h2>{showed.question}</h2>
          {work?<div aria-live="polite">
            {work.draft&&<div className="pending-answer"><small>正在生成 · 尚未通过核查</small><p>{work.draft}</p></div>}
            <Trace steps={work.steps} live/>
          </div>:<>
            {item.answer?<div className="answer-lines">{item.answer.split("\n").map((t,i)=>
              t.startsWith("【")&&t.endsWith("】")?<h4 className="paper-label" key={i}>{t.slice(1,-1)}</h4>:
              <p key={i}><Inline text={t} sources={item.sources} onSelect={select}/></p>)}</div>:
              <p>{item.sources.length?"在右侧逐条查看命中的原文。":"没有检索到相关段落，请调整关键词。"}</p>}
            {item.coverage?.length>1&&<div className="coverage-list">
              {item.coverage.map(g=><button key={g.doc_id} className={g.cited.length?"":"absent"} title={g.title} disabled={!g.available.length}
                onClick={()=>select((g.cited[0]||g.available[0])-1)}>
                <b>{brief(g.title||ready.find(p=>p.id===g.doc_id)?.title||"未命中",38)}</b>
                <span>检索 {g.available.length} 段</span><span>引用 {g.cited.length} 段</span>
              </button>)}
            </div>}
            {item.claims?.length>0&&<section className="claim-panel">
              <h3>逐句核查</h3>
              {item.claims.map((c,i)=> <button key={i} disabled={!c.claim||!c.refs?.length} onClick={()=>select((c.quote_ref||c.refs[0])-1)} className={"claim-row "+c.status}>
                <span>{verdicts[c.status]}</span>
                <p>{brief(c.claim||c.reason,88)}</p>{c.claim&&c.refs.length>0&&<ChevronRight size={15}/>}
              </button>)}
              <small>编号与数值核对不代表语义正确。标有“模型支持”的条目已额外复核，仍请点击原文确认。</small>
            </section>}
            {item.graph&&<p className="graph-find">局域图谱 · {item.graph.papers} 篇 · {item.graph.edges} 条引用<br/>{item.graph.core.map(n=>n.title+" ("+n.score.toFixed(3)+")").join(" / ")}</p>}
            {item.discoveries?.length>0&&<div className="external-finds"><b>相关摘要 · 未作为全文证据</b>
              {item.discoveries.map(p=><a key={p.id} href={p.url} target="_blank" rel="noreferrer">{p.title}</a>)}</div>}
            {item.trace?.length>0&&<details className="desk-details">
              <summary>查看检索与校验记录</summary><Trace steps={item.trace}/>
              <button className="text-button" onClick={()=>saveFile("知研-审计记录.json",JSON.stringify(item,null,2),"application/json")}>导出核查数据 JSON</button>
            </details>}
          </>}
        </article>}
      </div>
      <div className="rail-container" ref={rail}><EvidenceRail item={showed} index={index} setIndex={setIndex} openSource={openSource}/></div>
    </div>
  </section>
}

