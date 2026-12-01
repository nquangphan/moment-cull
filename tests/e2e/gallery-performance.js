async page => {
  await page.getByText('10.000 khoảnh khắc',{exact:true}).waitFor();
  await page.locator('.moment-card img').first().waitFor();
  const values=await page.evaluate(async ()=>{
    const scroller=document.querySelector('.gallery-scroll');
    let peak=0;
    const times=[];
    for(let i=0;i<110;i++){
      const now=await new Promise(r=>requestAnimationFrame(r));
      times.push(now);
      scroller.scrollTop=Math.round((scroller.scrollHeight-scroller.clientHeight)*i/109);
      peak=Math.max(peak,scroller.querySelectorAll('.photo-card').length);
    }
    const gaps=times.slice(1).map((time,i)=>time-times[i]).sort((a,b)=>a-b);
    return {frames:times.length,maxCardsMounted:peak,cssScrollPixels:scroller.scrollHeight,
      finalScroll:scroller.scrollTop,averageFrameMs:+((times.at(-1)-times[0])/(times.length-1)).toFixed(2),
      p95FrameMs:+gaps[Math.floor(gaps.length*.95)].toFixed(2)};
  });
  if(values.maxCardsMounted>150||values.finalScroll<100000)throw new Error(JSON.stringify(values));
  return values;
}
