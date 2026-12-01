async page => {
  await page.setViewportSize({width:1280,height:850});
  await page.goto('http://127.0.0.1:1424/');
  function button(name, root=page) { return root.getByRole('button',{name,exact:true}); }
  await button('Ảnh trùng tệp').click();
  const exact=page.getByRole('region',{name:'Ảnh trùng tệp'});
  await exact.getByText('1 nhóm · 2 ảnh trùng tệp',{exact:true}).waitFor();
  await exact.getByRole('button',{name:/^Mở nhóm/}).click();
  await exact.getByRole('checkbox',{name:/Chọn xuất scene-1-copy.jpg/}).waitFor();
  await button('Chọn ảnh trùng tệp',exact).click();
  await button('Thùng rác (1)',exact).click();
  const trash=page.getByRole('dialog',{name:'Chuyển tệp vào Thùng rác?'});
  await trash.getByText(/1 tệp sẽ chuyển/).waitFor();
  if(!await button('Chuyển vào Thùng rác',trash).isDisabled())throw Error('Trash must require explicit confirmation');
  await button('Hủy',trash).click();

  await button('Ảnh tương tự').click();
  const workspace=page.getByRole('region',{name:'Ảnh tương tự'});
  await workspace.getByText(/2 nhóm ·/).waitFor();
  const slider=workspace.getByRole('slider',{name:'Ngưỡng tương tự'});
  if(await slider.inputValue()!=='90')throw Error('Expected default threshold 90');
  const start=Date.now();
  await slider.focus();
  await slider.press('End');
  await workspace.getByText(/1 nhóm · 2 ảnh trong nhóm/).waitFor();
  const regroupMilliseconds=Date.now()-start;
  await button('Đặt lại ngưỡng 90',workspace).click();
  await workspace.getByText(/2 nhóm ·/).waitFor();
  const cards=workspace.locator('.similarity-card');
  await cards.nth(0).getByRole('checkbox',{name:'Chọn nhóm'}).check();
  await cards.nth(1).getByRole('checkbox',{name:'Chọn nhóm'}).check();
  await button('Gộp nhóm đã chọn',workspace).click();
  await workspace.getByRole('alert').getByText(/same Moment|khoảnh khắc/i).waitFor();
  await button('Khôi phục nhóm tự động',workspace).click();
  await workspace.getByText(/2 nhóm ·/).waitFor();
  await button('Mọi khoảnh khắc').click();
  await page.locator('.moment-card').first().click();
  await page.getByLabel('Chế độ khoảnh khắc').selectOption('groups');
  await workspace.getByText(/1 nhóm ·/).waitFor();
  await page.getByLabel('Chế độ khoảnh khắc').selectOption('best');
  await workspace.getByText(/Ảnh tốt nhất/).first().waitFor();

  await button('Tất cả ảnh').click();
  await button('scene-1-1.jpg').click({button:'right'});
  await page.getByRole('menuitem',{name:'Tìm ảnh tương tự'}).click();
  await workspace.getByText(/So với ảnh truy vấn/).first().waitFor();
  if(await workspace.getByRole('checkbox',{name:'So sánh scene-1-1.jpg',exact:true}).count())
    throw Error('Query photo appeared in redundant selection');
  await workspace.getByRole('checkbox',{name:'So sánh scene-1-copy.jpg',exact:true}).check();
  await button('So sánh',workspace).click();
  const compare=page.getByRole('dialog',{name:'So sánh ảnh'});
  await compare.locator('.viewer-pane').nth(1).waitFor();
  await button('100%',compare).click();
  await compare.locator('.pannable').nth(1).waitFor();
  await page.keyboard.press('Escape');
  await button('Mở ảnh truy vấn',workspace).click();
  const preview=page.getByRole('dialog',{name:'scene-1-1.jpg'});
  await preview.locator('.viewport').click({button:'right'});
  await preview.getByRole('menuitem',{name:'Tìm ảnh tương tự'}).click();
  await workspace.getByText(/So với ảnh truy vấn/).first().waitFor();
  await button('Về danh sách nhóm',workspace).click();
  if(await workspace.getByLabel('Phạm vi tương tự').locator('option[value=library]').count())throw Error('Library scope is deprecated');
  await workspace.getByText(/2 nhóm ·/).waitFor();
  return {regroupMilliseconds,cards:await cards.count()};
}
