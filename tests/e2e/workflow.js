async page => {
  await page.setViewportSize({width:1280,height:850});
  await page.goto("http://127.0.0.1:1421/");

  const assert = {equal(actual,expected){if(actual!==expected)throw new Error('Expected '+expected+', obtained '+actual);}};
  const gallery = page.getByRole('generic',{name:'Lưới ảnh'}).or(page.locator('.gallery-scroll')).first();
  await page.getByRole('button',{ name:'Nhập thư mục',exact:true }).first().click();
  await page.getByRole('textbox',{name:'Tên buổi chụp'}).fill('Playwright Review');
  await page.getByRole('checkbox',{name:'Phân tích sau khi nhập'}).uncheck();
  await page.getByRole('button',{name:'Nhập',exact:true}).click();
  await page.getByText('3 khoảnh khắc',{exact:true}).waitFor();
  const momentsTab=page.getByRole('navigation',{name:'Không gian làm việc'}).getByRole('button',{name:'Mọi khoảnh khắc',exact:true});
  await momentsTab.getByText('3',{exact:true}).waitFor();
  assert.equal(await momentsTab.getAttribute('aria-description'),'3 khoảnh khắc');
  await page.getByRole('navigation').getByRole('button',{name:'Tất cả ảnh',exact:true}).getByText('5',{exact:true}).waitFor();

  await page.locator('.moment-card img').first().waitFor();
  assert.equal(await page.locator('.moment-card').count(),3);
  await page.getByRole('slider',{name:/Khoảng cách khoảnh khắc/}).focus();
  await page.keyboard.press('End');
  await page.getByText('1 khoảnh khắc',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Hoàn tác trong thư viện'}).click();
  await page.getByText('3 khoảnh khắc',{exact:true}).waitFor();
  await page.locator('.moment-card').nth(0).click({modifiers:['Meta']});
  await page.locator('.moment-card').nth(1).click({modifiers:['Meta']});
  await page.getByRole('button',{name:'Gộp đã chọn'}).click();
  await page.getByText('2 khoảnh khắc',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Hoàn tác trong thư viện'}).click();
  await page.getByText('3 khoảnh khắc',{exact:true}).waitFor();
  await page.locator('.moment-card').first().click();
  await page.getByRole('button',{name:'portrait-02.jpg'}).click();
  await page.getByRole('button',{name:'Tách tại ảnh đã chọn'}).click();
  await page.getByRole('button',{name:'Về danh sách khoảnh khắc'}).click();
  await page.getByText('4 khoảnh khắc',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Hoàn tác trong thư viện'}).click();
  await page.getByText('3 khoảnh khắc',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Tất cả ảnh',exact:true}).click();
  await page.getByRole('button',{name:'portrait-01.jpg'}).dblclick();
  const preview=page.getByRole('dialog',{name:'portrait-01.jpg'});
  const canvas=preview.locator('.viewer-image');
  await canvas.waitFor();
  const bounds=await canvas.boundingBox();
  const extent=()=>canvas.evaluate(element=>{
    const {width,height}=element;
    const pixels=element.getContext('2d').getImageData(0,Math.floor(height/2),width,1).data;
    let from=0,to=width;
    while(from<width&&!pixels[from*4+3])from++;
    while(to>from&&!pixels[(to-1)*4+3])to--;
    return {left:from,width:to-from};
  });
  const sample=zoomPoint=>canvas.evaluate((element,point)=>{
    const rect=element.getBoundingClientRect();
    const x=Math.floor((point.x-rect.left)*element.width/rect.width);
    const y=Math.floor((point.y-rect.top)*element.height/rect.height);
    return [...element.getContext('2d').getImageData(x,y,1,1).data];
  },zoomPoint);
  const fit=await extent();
  const point={x:bounds.x+(fit.left+fit.width*.62)*bounds.width/(await canvas.evaluate(e=>e.width)),y:bounds.y+bounds.height*.4};
  const before=await sample(point);
  await page.mouse.move(point.x,point.y);
  await page.mouse.wheel(0,-200);
  await preview.locator('.pannable canvas[data-resolution="full"]').waitFor();
  const zoom=await extent();
  const after=await sample(point);
  if(zoom.width<=fit.width*1.2)throw new Error('Wheel did not zoom in');
  if(before.some((value,i)=>Math.abs(value-after[i])>28))
    throw new Error('Wheel zoom lost the subject under the cursor');

  const center={x:bounds.x+bounds.width/2,y:bounds.y+bounds.height/2};
  await page.mouse.move(center.x,center.y);
  await page.mouse.wheel(0,-5000);
  await page.waitForFunction(()=> {
    const element=document.querySelector('.viewer-image');
    return element.getContext('2d').getImageData(0,0,1,1).data[3]>0;
  });
  const centerColors=[];
  for(const to of [{x:0,y:0},{x:1190,y:790}]){
    await page.mouse.move(center.x,center.y);
    await page.mouse.down();
    await page.mouse.move(to.x,to.y,{steps:8});
    await page.mouse.up();
    const visible=await canvas.evaluate(element=>{
      const {width,height}=element;
      const context=element.getContext('2d');
      return [[2,2],[width-3,2],[2,height-3],[width-3,height-3]].every(([x,y])=>
        context.getImageData(x,y,1,1).data[3]>0);
    });
    if(!visible)throw new Error('Edge drag exposed a blank part of the photo');
    centerColors.push(await sample(center));
  }
  if(centerColors[0].every((value,i)=>value===centerColors[1][i]))
    throw new Error('Dragging did not pan the zoomed image');
  await page.mouse.move(bounds.x+bounds.width/2,bounds.y+bounds.height/2);
  await page.mouse.wheel(0,4000);
  await preview.locator('.viewport:not(.pannable)').waitFor();
  const restored=await extent();
  if(Math.abs(restored.width-fit.width)>2)throw new Error('Wheel did not return to Fit');
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'portrait-01.jpg'}).click();
  await page.getByRole('button',{name:'portrait-02.jpg'}).click({modifiers:['Shift']});
  await page.keyboard.press('c');
  const modal=page.getByRole('dialog',{name:'So sánh ảnh'});
  await modal.waitFor();
  assert.equal(await modal.locator('.viewer-pane').count(),2);
  await modal.getByRole('button',{name:'100%',exact:true}).click();
  await modal.locator('.pannable').nth(1).waitFor();
  assert.equal(await modal.locator('.pannable').count(),2);
  await modal.getByRole('button',{name:'Vừa khung',exact:true}).click();
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'portrait-03.jpg'}).click();
  await page.keyboard.press('p');
  await page.getByLabel('Lọc ảnh',{exact:true}).selectOption('kept');
  await gallery.getByRole('button',{name:'portrait-03.jpg'}).waitFor();
  await page.getByRole('button',{name:'Hoàn tác trong thư viện'}).click();
  await page.getByText('Không có ảnh phù hợp',{exact:true}).waitFor();
  await page.getByLabel('Lọc ảnh',{exact:true}).selectOption('all');
  await page.getByRole('button',{name:'portrait-05.jpg'}).click();
  await page.keyboard.press('Delete');
  const trash=page.getByRole('dialog',{name:'Chuyển tệp vào Thùng rác?'});
  await trash.getByText(/Ảnh cuối khoảnh khắc/).waitFor();
  assert.equal(await trash.getByRole('button',{name:'Chuyển vào Thùng rác'}).isDisabled(),true);
  await trash.getByRole('button',{name:'Hủy',exact:true}).click();
  await page.getByRole('button',{name:'portrait-05.jpg'}).click();
  await page.getByRole('button',{name:'Khóa ảnh',exact:true}).click();
  await page.getByRole('button',{name:'Mở khóa ảnh',exact:true}).waitFor();
  await page.getByRole('button',{name:'Chuyển vào Thùng rác',exact:true}).click();
  await page.getByRole('alert').filter({hasText:'Tệp portrait-05.jpg đang bị khóa.'}).waitFor();
  await page.getByRole('dialog').getByRole('button',{name:'Hủy',exact:true}).click();
  await page.getByRole('textbox',{name:'Tìm trong thư viện'}).fill('portrait-04');
  await page.getByText('1 ảnh',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Xóa tìm kiếm'}).click();
  await page.getByRole('button',{name:'Tùy chọn'}).click();
  const prefs=page.getByRole('dialog',{name:'Tùy chọn'});
  await prefs.getByRole('heading',{name:'Tùy chọn',exact:true}).waitFor();
  assert.equal(await page.locator('html').getAttribute('lang'),'vi');
  assert.equal(await prefs.getByLabel('Ngôn ngữ').count(),0);
  await prefs.getByRole('heading',{name:'Mô hình AI cục bộ'}).waitFor();
  await prefs.getByRole('button',{name:'Đóng',exact:true}).waitFor();
  await page.getByLabel('Giao diện').selectOption('light');
  await page.locator('html[data-theme="light"]').waitFor();
  await page.getByLabel('Giao diện').selectOption('dark');
  await page.keyboard.press('Escape');
  return {importedFiles:5, initialMoments:3, comparedPanes:2, checked:'regroup, manual merge/split, undo, multi-select, cursor wheel zoom/pan, compare zoom, keep/filter, Trash preview/Cancel, search, Vietnamese UI and theme'};
}
