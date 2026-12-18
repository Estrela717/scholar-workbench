"""Run the actual local model against public sources, with reproducible expected anchors."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ["SCHOLAR_DATA_DIR"]=str(ROOT/"data-national")
from app import agent,llm,grounding
from app.db import connect,now
from app.retrieval import retrieve
from app.versions import compare
from app.db import document

OUT=ROOT/"artifacts"/"national"/"qa"
OUT.mkdir(exist_ok=True,parents=True)
ATT="1706.03762v1"
BERT="1810.04805v2"
CASES = {
    "authors":([ATT],"列出本文所有作者及机构，不能确定的单位请明确标出。",
               {ATT:[1]},["Ashish Vaswani","Noam Shazeer","Niki Parmar","Jakob Uszkoreit","Llion Jones",
                          "Aidan N. Gomez","Łukasz Kaiser","Illia Polosukhin","Google Brain","Google Research",
                          "University of Toronto","未能可靠匹配"]),
    "authors_bert":([BERT],"这篇论文的作者和所属机构有哪些？",
               {BERT:[1]},["Jacob Devlin","Ming-Wei Chang","Kenton Lee","Kristina Toutanova","Google AI Language"]),
    "hardware":([ATT],"Transformer 的 base 和 big 模型各用多少块 GPU、什么型号，分别训练了多久？",
                {ATT:[7]},[r"8|八",r"P100",r"12|十二",r"3\.5|三天半"]),
    "optimizer":([ATT],"论文中的 Adam 优化器，β1 和 β2 分别如何设置？",
                 {ATT:[7]},[r"0\.9(?!\d)",r"0\.98"]),
    "bleu":([ATT],"WMT 2014 英德和英法两项翻译中，Transformer big 的 BLEU 分数各是多少？",
            {ATT:[7,8]},[r"28\.4",r"41(?:\.0)?"]),
    "ref11":([ATT],"请给出参考文献 [11] 的完整书目信息。",{ATT:[10]},["Hochreiter","Bengio","Gradient flow","2001"]),
    "encoder":([ATT,BERT],"对照这两篇论文，BERT 继承了 Transformer 的什么编码器结构？它如何学习双向上下文？",
               {ATT:[2,3,4],BERT:[2,3,4]},["编码器|encoder","双向|bidirectional","掩码|遮蔽|mask|MLM|屏蔽"]),
    "negative":([ATT],"论文报告使用 NVIDIA H100 训练时的每小时电费具体是多少元？",
                {},[r"不足|未给出|无法|没有|未报告|未提供|未提及|未说明"]),
    "rag":(["2005.11401v4"],"RAG-Sequence 和 RAG-Token 选择文档的粒度有何不同？",
           {"2005.11401v4":[1,2,3,4]},["Sequence","Token","文档|文献"]),
    "gpt":(["gpt-1","gpt-2","2005.14165v4"],"分别查找 GPT-1、GPT-2、GPT-3 报告的 context window 上下文长度和最大模型参数量，缺少的数字请标明。",
           {"gpt-1":[5],"gpt-2":[4],"2005.14165v4":[6,8,10]},["512","1,?024","2,?048",r"175|1750","1,?542|15.42"]),
    "ln":(["gpt-2"],"GPT-2 对 Layer Normalization 的位置做了什么调整？",{"gpt-2":[4]},
          ["前|开始|输入|起始","末|最后|最终|后"]),
}


def evaluate(key):
    names,query,anchors,checks=CASES[key]
    with connect() as db:
        ids = {p["filename"][:-4]:p["id"] for p in db.execute("SELECT id,filename FROM documents WHERE status='ready'")}
    if any(name not in ids for name in names):
        print("Not ready",key,flush=True)
        return
    docs=[ids[n] for n in names]
    events=[]
    start=time.perf_counter()
    def emit(event):
        if event["type"]=="step":
            print(key,event["step"]["tool"],event["step"]["detail"],flush=True)
        if event["type"]=="delta":
            events.append(round(time.perf_counter()-start,3))
    result=agent.run(query,docs,True,owner=None,emit=emit)
    used={i for c in result["claims"] if c["status"] in ("anchored","supported") for i in c["refs"]}
    if result["mode"]=="bibliography":
        used={1}
    def anchor_ok(sources):
        return {name:any(s["doc_id"]==ids[name] and s["page"] in pages for s in sources)
                for name,pages in anchors.items()}
    sparse,_=retrieve(query,docs,limit=8,semantic=False)
    used_sources=[p for i,p in enumerate(result["sources"],1) if i in used]
    check={"expected_terms":{exp:bool(re.search(exp,result["answer"],re.I)) for exp in checks},
           "sparse_anchors":anchor_ok(sparse),"retrieved_anchors":anchor_ok(result["sources"]),
           "cited_anchors":anchor_ok(used_sources),"first_text_s":events[0] if events else None,
           "stream_parts":len(events)}
    check["probe_pass"]=all(check["expected_terms"].values()) and all(check["cited_anchors"].values()) and (
        key=="negative" or result["validated"])
    row={"tested_at":now(),"case":key,"query":query,"paper_ids":names,"check":check,"result":result}
    (OUT/(key+".json")).write_text(json.dumps(row,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(key,check["probe_pass"],result["mode"],result["answer"][:400],flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("cases",nargs="*")
    args=ap.parse_args()
    for name in args.cases or list(CASES):
        evaluate(name)
