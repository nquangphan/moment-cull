async page => {
  await page.setViewportSize({width:920,height:620});
  const longName='portrait-03-Ảnh-chụp-dài-để-kiểm-tra-phần-thông-tin-dưới-ảnh.jpg';
  await page.goto('http://127.0.0.1:1423');
  await page.getByText('3 khoảnh khắc',{exact:true}).waitFor();
  await page.evaluate(()=>window.momentCullTest.rpc({v:1,op:'update_settings',args:{values:{sensitivity:18}}}));
  await page.reload();
  await page.getByRole('heading',{name:'Mọi khoảnh khắc'}).waitFor();
  await page.getByRole('slider',{name:/Độ nhạy mất nét 18/}).waitFor();
  const sidebar=page.getByRole('navigation',{name:'Không gian làm việc'});
  for(const [label,count] of [['Mọi khoảnh khắc',3],['Tất cả ảnh',5],['Ảnh hỏng',0],['Cần xem lại',1],['Đã loại',0],['Khu vực lọc ảnh',3],
      ['Lỗi tệp',0],['Nhật ký Thùng rác',0]]){
    await sidebar.getByRole('button',{name:label,exact:true}).getByText(String(count),{exact:true}).waitFor();
  }
  await sidebar.getByRole('button',{name:'Cần xem lại',exact:true}).click();
  const photos=page.locator('.gallery-scroll');
  await page.getByText('App đã phân tích các ảnh này nhưng kết quả chưa rõ. Hãy mở ảnh để tự kiểm tra độ nét.',{exact:true}).waitFor();
  await photos.getByRole('button',{name:'portrait-04.jpg'}).waitFor();
  if(await photos.getByRole('button',{name:longName}).count())
    throw new Error('Low-confidence blur suspects must not also appear in Needs Review');
  if(await photos.getByRole('button',{name:'portrait-05.jpg'}).count())
    throw new Error('High sharpness alone should not leave this photo in Needs Review');
  if(await photos.getByRole('button',{name:'portrait-02.jpg'}).count())
    throw new Error('High confidence with a low score and a blur signal belongs in Suspected Blur');
  await sidebar.getByRole('button',{name:'Tất cả ảnh',exact:true}).click();
  await page.getByRole('combobox',{name:'Lọc ảnh'}).selectOption('possible_blur');
  const suspect=photos.getByRole('button',{name:'portrait-02.jpg'});
  await suspect.getByText('Nghi mất nét',{exact:true}).waitFor();
  await suspect.getByText('Tin cậy cao · 84%',{exact:true}).waitFor();
  await suspect.dblclick();
  await page.getByRole('dialog',{name:'portrait-02.jpg'}).getByText('Nghi mất nét',{exact:true}).waitFor();
  await page.keyboard.press('Escape');
  await sidebar.getByRole('button',{name:'Tất cả ảnh',exact:true}).click();
  const sharpCard=photos.getByRole('button',{name:'portrait-05.jpg'});
  await sharpCard.getByText('Nét',{exact:true}).waitFor();
  await sharpCard.getByText('Tin cậy thấp · 46%',{exact:true}).waitFor();
  await sharpCard.dblclick();
  await page.getByRole('dialog',{name:'portrait-05.jpg'}).getByText('Nét',{exact:true}).waitFor();
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Chọn ảnh mờ',exact:true}).click();
  await page.getByRole('status').filter({hasText:'Chưa có ảnh đủ điều kiện chọn tự động'}).waitFor();
  const gallery=page.locator('.gallery-scroll');
  await gallery.getByRole('button',{name:longName}).waitFor();
  await gallery.getByRole('button',{name:'portrait-02.jpg'}).waitFor();
  if(await gallery.locator('.photo-card').count()!==2)throw new Error('Unexpected review list');
  if(await gallery.locator('.photo-card').first().getAttribute('aria-label')!==longName)throw new Error('Expected least-sharp first');
  if(!(await page.getByRole('button',{name:'Chuyển vào Thùng rác',exact:true}).isDisabled()))throw new Error('Review photos were automatically selected');
  const thumbnails=page.getByRole('slider',{name:'Kích thước ảnh thu nhỏ'});
  await thumbnails.press('Home');
  const lowCard=gallery.getByRole('button',{name:longName});
  await lowCard.getByText('Tin cậy thấp · 60%',{exact:true}).waitFor();
  await gallery.getByRole('button',{name:'portrait-02.jpg'}).getByText('Tin cậy cao · 84%',{exact:true}).waitFor();
  const unclipped=await lowCard.evaluate(card=>{
    const bounds=card.getBoundingClientRect();
    const name=card.querySelector('.card-filename');
    const confidence=card.querySelector('.confidence-badge');
    return name.getBoundingClientRect().height>=24&&name.scrollWidth<=name.clientWidth+1&&
      confidence.getBoundingClientRect().bottom<=bounds.bottom;
  });
  if(!unclipped)throw new Error('The full filename and confidence must fit the compact card');
  await lowCard.dblclick();
  const viewer=page.getByRole('dialog',{name:longName});
  const viewerConfidence=viewer.getByText('Tin cậy thấp · 60%',{exact:true});
  await viewerConfidence.waitFor();
  const caption=await viewer.locator('.viewer-caption .viewer-identity strong').boundingBox();
  const confidenceBounds=await viewerConfidence.boundingBox();
  if(!caption||caption.y+caption.height>620||!confidenceBounds||confidenceBounds.y+confidenceBounds.height>620)
    throw new Error('Viewer caption and confidence must be visible in the minimum-size window');
  await page.keyboard.press('Escape');
  await page.getByRole('navigation').getByRole('button',{name:/Mọi khoảnh khắc/}).click();
  await page.getByRole('heading',{name:'Mọi khoảnh khắc'}).waitFor();
  const slider=page.getByRole('slider',{name:/Độ nhạy mất nét/});
  await slider.focus();
  await slider.press('End');
  await page.waitForFunction(()=>document.querySelector('#sensitivity')?.value==='100');
  await page.getByRole('button',{name:'Chọn ảnh mờ',exact:true}).click();
  await page.getByText('1 đã chọn',{exact:true}).waitFor();
  const filter=page.getByRole('combobox',{name:'Lọc ảnh'});
  if(await filter.locator('option:checked').textContent()!=='Ảnh mờ')throw new Error('Unexpected blur status label');
  await gallery.getByRole('button',{name:'portrait-02.jpg',pressed:true}).waitFor();
  if(await gallery.getByRole('button',{name:longName}).count())throw new Error('Low-confidence blur suspects must stay out of automatic selection');
  await page.getByRole('button',{name:'Bỏ chọn ảnh mờ',exact:true}).click();
  await gallery.getByRole('button',{name:'portrait-02.jpg',pressed:false}).waitFor();
  if(!(await page.getByRole('button',{name:'Chuyển vào Thùng rác',exact:true}).isDisabled()))
    throw new Error('Toggling off must clear the automatic selection');
  await page.getByRole('button',{name:'Chọn ảnh mờ',exact:true}).click();
  await gallery.getByRole('button',{name:'portrait-02.jpg',pressed:true}).waitFor();
  await sidebar.getByRole('button',{name:'Cần xem lại'}).getByText('1',{exact:true}).waitFor();
  await page.getByRole('textbox',{name:'Tìm trong thư viện'}).fill('portrait-02');
  await sidebar.getByRole('button',{name:'Tất cả ảnh',exact:true}).getByText('1',{exact:true}).waitFor();
  await sidebar.getByRole('button',{name:'Ảnh hỏng',exact:true}).getByText('0',{exact:true}).waitFor();
  return 'Compact captions, confidence, protected selection, selection toggle, and sidebar counts passed';
}
