async page => {
  await page.setViewportSize({width:1400,height:900});
  await page.goto('http://127.0.0.1:1425/');
  const button=(name,root=page)=>root.getByRole('button',{name,exact:true});
  await button('Nhập thư mục',page.getByRole('banner')).click();
  await page.getByRole('dialog').getByRole('button',{name:/^Nhập/}).click();
  await page.locator('.moment-card').first().waitFor();
  await page.getByText(/3 khoảnh khắc/).waitFor();
  await page.waitForFunction(()=>document.querySelectorAll('.moment-card .card-metadata').length&&
    [...document.querySelectorAll('.moment-card .card-metadata')].some(el=>/2\/2 đã quét/.test(el.textContent)));
  await button('Tất cả ảnh').click();
  const exportCheckbox=page.getByRole('checkbox',{name:'Chọn xuất portrait-01.jpg',exact:true});
  await exportCheckbox.check();
  await page.getByText('1 đã chọn xuất',{exact:true}).waitFor();
  await page.reload();
  await button('Tất cả ảnh').click();
  await page.getByText('1 đã chọn xuất',{exact:true}).waitFor();
  if(!await exportCheckbox.isChecked())throw Error('Selection did not survive reload');
  await page.getByText('Lựa chọn xuất · Toàn buổi',{exact:true}).click();
  await button('Chọn ảnh tốt nhất').click();
  await page.waitForFunction(()=>[...document.querySelectorAll('.selection-count')].some(
    el=>Number(el.textContent.split(' ')[0])>=2));
  await page.getByRole('checkbox',{name:'Ẩn ảnh hỏng',exact:true}).check();
  const count=await page.locator('.selection-count[aria-live]').textContent();
  await button('Xuất ảnh đã chọn').click();
  let modal=page.getByRole('dialog',{name:'Xuất ảnh đã chọn'});
  await button('Chọn thư mục đích',modal).click();
  await modal.getByText(/tệp · .*MB · Còn trống/).waitFor();
  await button('Xác nhận sao chép',modal).click();
  await modal.getByText('Hoàn tất',{exact:true}).waitFor({timeout:30000});
  await modal.getByRole('button',{name:'Đóng',exact:true}).last().click();
  await button('Lịch sử xuất').click();
  modal=page.getByRole('dialog',{name:'Lịch sử xuất ảnh'});
  await modal.getByRole('button',{name:/Selected_Photos/}).click();
  await modal.getByText('Hoàn tất',{exact:true}).waitFor();
  await modal.getByRole('button',{name:'Đóng',exact:true}).last().click();
  await button('Ảnh hỏng').click();
  await page.getByRole('combobox',{name:'Lọc theo lý do'}).waitFor();
  await button('Mọi khoảnh khắc').click();
  await page.locator('.moment-card').first().click();
  await page.getByLabel('Chế độ khoảnh khắc').selectOption('groups');
  const workspace=page.getByRole('region',{name:'Ảnh tương tự'});
  if(await workspace.getByLabel('Phạm vi tương tự').locator('option[value=library]').count())
    throw Error('Cross-Moment library search should be unavailable');
  return {sessionSelection:count,history:true,momentOnly:true};
}
