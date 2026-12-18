/** Local browser checks. Each scenario runs against a live backend using public sample PDFs. */
import {chromium} from "playwright";
import fs from "node:fs/promises";
import assert from "node:assert/strict";
import path from "node:path";

const root=process.env.SCHOLAR_TEST_URL||"http://127.0.0.1:5178";
const out=path.resolve("output","national-qa","ui");
await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:process.env.PW_CHANNEL||"msedge",headless:true});
const page=await browser.newPage({viewport:{width:1536,height:960},reducedMotion:"reduce",locale:"zh-CN"});
const errors=[];
const result={browser:browser.version(),cases:[],errors};
page.on("pageerror",e=>errors.push(e.message));
page.on("console",msg=>{if(msg.type()==="error"&&!msg.text().includes("favicon"))errors.push(msg.text().slice(0,240))});
page.on("response",res=>{if(res.status()>=400) errors.push([res.status(),new URL(res.url()).pathname])});
page.setDefaultTimeout(22000);
const button=(text)=>page.getByRole("button",{name:text,exact:true}).first();
const nav=(text)=>page.locator(".sidebar nav button",{hasText:text}).click();
const wait=ms=>page.waitForTimeout(ms);
async function shot(name,selector=""){
  if(selector)await page.locator(selector).first().waitFor({state:"visible"});
  await page.evaluate(()=>document.fonts.ready);
  await page.evaluate(async()=>{await Promise.all([...document.images].filter(el=>el.getBoundingClientRect().top<window.innerHeight).map(el=>el.decode().catch(()=>{})))});
  await wait(340);
  const width=await page.evaluate(()=>[document.documentElement.scrollWidth,window.innerWidth]);
  result.cases.push({name,width});
  await page.screenshot({path:path.join(out,name+".png")});
  if(width[0]>width[1]+2)errors.push([name,"horizontal overflow",width]);
  console.log("View",name,width.join("/"));
}
const scenarios={
 async reader(){
   await page.getByRole("searchbox",{name:"搜索文献"}).fill("1706.03762v1");
   await page.locator('.paper-title[title="1706.03762v1.pdf"]').click();
   const goto=async n=>{
     const input=page.getByLabel("跳转页码");
     await input.fill(String(n));await input.press("Enter");await page.getByAltText("PDF 第 "+n+" 页").waitFor();
     await wait(420);
   };
   await goto(2);await shot("reading",".passage-zh");
   const ref=page.getByRole("button",{name:"查看文献 11",exact:true}).first();
   await ref.scrollIntoViewIfNeeded();await wait(160);
   const from=await page.locator(".notes-viewport").evaluate(el=>el.scrollTop);
   await ref.click();
   await shot("reference",".ref-detail .mention");
   assert.match(await page.locator(".ref-detail").innerText(),/Hochreiter/);
   assert.equal(await page.getByLabel("跳转页码").inputValue(),"10");
   await button("返回引用处").click();
   await page.getByAltText("PDF 第 2 页").waitFor();await wait(520);
   const back=await page.locator(".notes-viewport").evaluate(el=>el.scrollTop);
   console.log("Restoration",from,back);result.scrollBackDiff=Math.abs(from-back);assert.ok(result.scrollBackDiff<=8);
   await ref.click();await page.locator(".ref-detail .mention").last().click();await page.getByAltText("PDF 第 6 页").waitFor();
   await goto(3);await button("图表公式").click();await page.locator(".formula-render").first().waitFor();
   await page.locator(".formula-render").first().scrollIntoViewIfNeeded();await shot("math",".formula-render");
   await goto(8);await button("图表公式").click();await shot("table",".reading-table");
   await goto(2);
   await page.getByTitle("放大原文").click();await page.getByTitle("放大原文").click();
   const sync=()=>page.evaluate(()=>[...document.querySelectorAll(".original-viewport,.notes-viewport")].map(el=>[el.scrollTop,el.scrollHeight-el.clientHeight]));
   await wait(480);await page.locator(".original-viewport").evaluate(el=>el.scrollTop=(el.scrollHeight-el.clientHeight)*.72);
   await wait(380);const s1=await sync();await page.locator(".notes-viewport").evaluate(el=>el.scrollTop=(el.scrollHeight-el.clientHeight)*.07);
   await wait(370);const s2=await sync();result.scrolling={s1,s2};console.log("Scrolling",s1,s2);
   assert.ok(s1[1][0]>0&&s2[0][0]<s1[0][0],"linked scrolling");
   await page.locator(".doc-selector select").selectOption({label:"Understanding Deep Learning"});
   await page.locator(".reader-outline").first().waitFor();
   await goto(541);await shot("last-page",".pdf-image");
   await page.setViewportSize({width:390,height:844});
   await shot("reading-mobile");
 },

 async library(){
   await page.locator(".shelf-row").first().waitFor();
   await page.locator(".inbox").waitFor();
   await shot("library");
   await page.keyboard.press("Control+k");await page.keyboard.type("1706.03762");
   assert.ok(await page.locator(".shelf-row").count()>=2);
   await page.getByRole("searchbox",{name:"搜索文献"}).fill("");
   await page.locator(".inbox .button").first().click();
   await shot("version",".version-excerpt");
   assert.match(await page.locator(".match-note").innerText(),/v7/);
   await page.keyboard.press("Escape");
   await page.setViewportSize({width:390,height:844});
   await shot("library-mobile");
   await page.setViewportSize({width:1366,height:768});
   await shot("library-laptop");
   await page.setViewportSize({width:1536,height:960});
   await nav("文献问答");await shot("research-desk",".ask-box");
 },
};
try{
 const cases=process.argv.slice(2);
 for(const name of cases.length?cases:Object.keys(scenarios)){
   console.log("Start",name);
   await page.goto(root,{waitUntil:"domcontentloaded"});
   await page.locator(".shelf-row").first().waitFor();
   await scenarios[name]();
 }
} catch(e){
 console.error(String(e).slice(0,650));
 errors.push(String(e).slice(0,350));
 await page.screenshot({path:path.join(out,"failure.png")}).catch(()=>{});
}finally{
 await browser.close();
 await fs.writeFile(path.join(out,"checks-"+(process.argv.slice(2).join("-")||"all")+".json"),JSON.stringify(result,null,2));
 if(errors.length){console.error(errors.slice(0,12));process.exitCode=1}
}
