// Run against the bundled divider and any supplied standalone exports.
const {chromium} = require('playwright-core')
const {pathToFileURL} = require('node:url')
const path = require('node:path')
const assert = require('node:assert/strict')

;(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM})
  try {
    const ctx = await browser.newContext({reducedMotion:'reduce'})
    const page = await ctx.newPage()
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    page.setDefaultTimeout(5000)
    await page.goto(pathToFileURL(path.resolve(__dirname,'../../solder.html')).href)
    await page.locator('#boards a').first().click()
    await page.waitForSelector('#board path')
    const label = () => page.locator('#info').innerText()
    const first = await label()
    await page.keyboard.press('ArrowRight')
    assert.notEqual(await label(),first)
    await page.keyboard.press('ArrowLeft')
    assert.equal(await label(),first)
    await page.locator('#info .go').click()
    await page.reload()
    await page.waitForSelector('#board path')
    assert.notEqual(await label(),first)
    await page.locator('#back').click()
    await page.waitForSelector('#boards a')
    for (const file of process.argv.slice(2)) {
      await page.goto(pathToFileURL(path.resolve(file)).href)
      await page.waitForSelector('#board path')
      assert(await page.locator('#back').isHidden())
      assert((await label()).length>0)
      console.log(path.basename(file),await page.locator('#board [data-ref]').count())
    }
    assert.deepEqual(errors,[])
  } finally {
    await browser.close()
  }
})().catch(error => {console.error(error); process.exitCode=1})
