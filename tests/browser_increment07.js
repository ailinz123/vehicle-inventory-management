// Run with Playwright's page fixture against an isolated General demo on port 5057.
// Never point this verification at the working business database.
async (page) => {
  const check = (value, message) => { if (!value) throw new Error(message); };
  await page.emulateMedia({reducedMotion: 'reduce'});
  await page.goto('http://127.0.0.1:5057/accounts');
  await page.getByRole('button', {name: 'Continue as East Regional BA 01', exact: true}).click();
  for (const width of [1440, 390]) {
    await page.setViewportSize({width, height: 900});
    await page.goto('http://127.0.0.1:5057/inventory');
    await page.waitForLoadState('load');
    const before = await page.locator('#inventory-results').innerText();
    const url = page.url();
    await page.locator('#model').selectOption('1');
    await page.waitForFunction(() => document.querySelector('#facet-feedback').textContent.startsWith('Options updated'));
    check(before === await page.locator('#inventory-results').innerText(), 'Draft replaced results');
    check(url === page.url(), 'Draft changed applied URL');
    await page.getByRole('button', {name: 'Apply filters', exact: true}).click();
    await page.waitForLoadState('load');
    check(before !== await page.locator('#inventory-results').innerText(), 'Apply did not update results');
    check(await page.locator('#inventory-results .table-responsive').evaluate(e => getComputedStyle(e).overflowY === 'hidden'), 'Internal vertical scrolling');
    const applied = await page.locator('#inventory-results').innerText();
    await page.locator('#price_min').fill('9999999999999');
    await page.waitForFunction(() => document.querySelector('#facet-feedback').textContent.startsWith('Check'));
    check(applied === await page.locator('#inventory-results').innerText(), 'Invalid draft replaced results');
    await page.goto('http://127.0.0.1:5057/regional');
    await page.getByRole('button', {name: 'Analyze inventory'}).click();
    await page.waitForLoadState('load');
    await page.waitForFunction(() => document.querySelector('#explorer-results').getBoundingClientRect().top < innerHeight);
    check(await page.locator('.structure-grid > section').count() === 6, 'Expected six analyses');
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Page overflows horizontally');
  }
  return 'Desktop/mobile draft/apply, invalid draft, scrolling and result anchor passed';
}
