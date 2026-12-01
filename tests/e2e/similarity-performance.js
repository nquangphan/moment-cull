async page => {
  await page.setViewportSize({width:1360,height:880});
  await page.goto('http://127.0.0.1:1422/');
  const start=Date.now();
  await page.getByRole('button',{name:'Ảnh tương tự',exact:true}).click();
  const workspace=page.getByRole('region',{name:'Ảnh tương tự'});
  await workspace.getByText(/10000 ảnh riêng/).waitFor();
  const readyMilliseconds=Date.now()-start;
  await workspace.getByRole('checkbox',{name:'Ảnh riêng',exact:true}).check();
  await workspace.locator('.similarity-member').first().waitFor();
  const report=await page.evaluate(async ()=>{
    const scroller=document.querySelector('.similarity-workspace .gallery-scroll');
    let peak=0;
    const timestamps=[];
    for(let i=0;i<80;i++){
      const now=await new Promise(requestAnimationFrame);
      timestamps.push(now);
      scroller.scrollTop=(scroller.scrollHeight-scroller.clientHeight)*i/79;
      peak=Math.max(peak,scroller.querySelectorAll('.similarity-member').length);
    }
    const gaps=timestamps.slice(1).map((time,i)=>time-timestamps[i]).sort((a,b)=>a-b);
    return {mountedCards:peak,finalScroll:scroller.scrollTop,frameP95Milliseconds:+gaps[Math.floor(.95*gaps.length)].toFixed(2)};
  });
  if(report.mountedCards>150||report.finalScroll<100000)throw Error(JSON.stringify(report));
  return {photos:10000,readyMilliseconds,...report};
}
