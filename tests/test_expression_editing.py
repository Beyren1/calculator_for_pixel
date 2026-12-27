"""Offline WebView-style regression tests: uv run --with playwright python -m unittest discover -s tests."""
from pathlib import Path
import tempfile
import unittest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]

class ExpressionEditing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.html = Path(cls.tmp.name) / 'index.html'
        cls.html.write_text('<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>[hidden]{display:none!important}</style></head><body>'+ (ROOT/'web/calculator.html').read_text() + '</body></html>')

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.playwright.stop(); cls.tmp.cleanup()

    def setUp(self):
        self.context = self.browser.new_context(viewport={'width':393,'height':852}, device_scale_factor=2, is_mobile=True, has_touch=True)
        self.page = self.context.new_page()
        self.page.set_default_timeout(4000)
        self.page.add_init_script('''window.testClipboard = ''; window.AndroidBridge = {copy(text){window.testClipboard=text},pasteText(id){window.onPasteText(id,window.testClipboard)},vibrate(){},setTheme(){}};''')
        self.errors = []
        self.page.on('pageerror', lambda e: self.errors.append(str(e)))
        self.page.route('https://**/*', lambda route: route.abort())
        self.page.goto(self.html.as_uri())
        self.page.locator('#base button').first.wait_for()

    def tearDown(self):
        try: self.assertEqual(self.errors, [])
        finally: self.context.close()

    def key(self, k): self.page.locator(f'#app button[data-k="{k}"]').click()
    def enter(self, text):
        for k in text: self.key(k)
    def expr(self, field='#expr'):
        return self.page.locator(field+' .ch').all_text_contents()
    def tap_before(self, field, i):
        b=self.page.locator(f'{field} .ch[data-i="{i}"]').bounding_box()
        self.page.touchscreen.tap(b['x']+1,b['y']+b['height']/2)

    def test_select_all_and_replace(self):
        self.enter('123+45')
        self.page.locator('#expr').focus()
        self.page.keyboard.press('ControlOrMeta+a')
        self.key('7')
        self.assertEqual(''.join(self.expr()),'7')

    def test_touch_tap_edit_and_backspace(self):
        self.enter('123+45')
        self.tap_before('#expr',1)
        self.key('9'); self.assertEqual(''.join(self.expr()),'1923+45')
        self.page.keyboard.press('Backspace'); self.assertEqual(''.join(self.expr()),'123+45')

    def test_long_expression_can_reach_left_edge(self):
        self.page.locator('#expr').focus()
        self.page.keyboard.type('1234567890'*12)
        self.page.keyboard.press('Home')
        self.assertEqual(self.page.locator('#expr').evaluate('(e)=>e.scrollLeft'),0)
        self.key('9')
        self.assertTrue(''.join(self.expr()).startswith('912345'))

    def test_first_tap_places_caret_in_formula(self):
        self.page.locator('.tab[data-tab="2"]').click()
        field=self.page.locator('#eqIn'); field.tap()
        self.page.keyboard.type('12345')
        self.page.keyboard.press('Escape')
        self.tap_before('#eqIn',1)
        self.page.keyboard.type('9')
        self.assertEqual(''.join(self.expr('#eqIn')),'192345')

    def test_edit_menu_select_all_then_delete(self):
        self.enter('123+45')
        self.page.locator('#editExprBtn').click()
        self.page.get_by_role('button',name='Выделить всё',exact=True).click()
        self.page.keyboard.press('Backspace')
        self.assertEqual(self.expr(),[])

    def touch(self, points, hold=0):
        cdp=self.context.new_cdp_session(self.page)
        point=lambda xy: {'x':xy[0],'y':xy[1],'id':0}
        cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[point(points[0])]})
        if hold: self.page.wait_for_timeout(hold)
        for xy in points[1:]: cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[point(xy)]})
        cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
        cdp.detach()

    def test_touch_drag_cursor(self):
        self.enter('123+45')
        handle=self.page.locator('#expr .caret-handle').bounding_box()
        dest=self.page.locator('#expr .ch[data-i="1"]').bounding_box()
        x=handle['x']+handle['width']/2; y=handle['y']+handle['height']/2
        to_x=dest['x']+1; to_y=dest['y']+dest['height']/2
        self.touch([(x,y),((x+to_x)/2,to_y),(to_x,to_y)])
        self.key('9'); self.assertEqual(''.join(self.expr()),'1923+45')

    def test_touch_long_press_select_and_cut(self):
        self.enter('123+45')
        char=self.page.locator('#expr .ch[data-i="1"]').bounding_box()
        self.touch([(char['x']+char['width']/2,char['y']+char['height']/2)],hold=570)
        self.assertEqual(self.page.locator('#expr .ch.selected').all_text_contents(),list('123'))
        self.page.get_by_role('button',name='Вырезать',exact=True).click()
        self.assertEqual(''.join(self.expr()),'+45')
        self.assertEqual(self.page.evaluate('window.testClipboard'),'123')
        self.page.locator('#editExprBtn').click(); self.page.locator('#editMenu').get_by_role('button',name='Вставить',exact=True).click()
        self.assertEqual(''.join(self.expr()),'123+45')

    def test_touch_pan_long_expression(self):
        self.page.locator('#expr').focus(); self.page.keyboard.type('1234567890'*12)
        el=self.page.locator('#expr'); before=el.evaluate('(e)=>e.scrollLeft')
        b=el.bounding_box(); y=b['y']+b['height']/2
        self.touch([(b['x']+40,y),(b['x']+100,y),(b['x']+190,y)])
        self.assertLess(el.evaluate('(e)=>e.scrollLeft'),before)
        self.assertEqual(''.join(self.expr()),'1234567890'*12)

    def test_clipboard_formula_field(self):
        self.page.locator('.tab[data-tab="2"]').click()
        field=self.page.locator('#eqIn'); field.tap(); self.page.keyboard.type('12345')
        self.page.keyboard.press('ControlOrMeta+a')
        self.page.keyboard.type('2x=4')
        self.assertEqual(''.join(self.expr('#eqIn')),'2x=4')
        self.page.keyboard.press('ControlOrMeta+a')
        self.page.evaluate("window.testClipboard='3x=6'")
        # Android-style clipboard request uses a dedicated callback from the bridge.
        ch=field.locator('.ch').first.bounding_box(); self.touch([(ch['x']+3,ch['y']+ch['height']/2)],hold=570)
        self.page.get_by_role('button',name='Выделить всё',exact=True).click(); self.page.locator('#editMenu').get_by_role('button',name='Вставить',exact=True).click()
        self.assertEqual(''.join(self.expr('#eqIn')),'3x=6')

    def test_collapsed_selection_does_not_replace_next_digit(self):
        self.enter('123'); self.page.locator('#expr').focus()
        self.page.keyboard.press('Shift+ArrowLeft'); self.page.keyboard.press('Shift+ArrowRight')
        self.enter('45'); self.assertEqual(''.join(self.expr()),'12345')

    def test_regular_calculations_still_work(self):
        self.enter('12+34'); self.key('='); self.assertEqual(self.page.locator('#result').inner_text(),'46')
        self.key('×'); self.key('2'); self.key('='); self.assertEqual(self.page.locator('#result').inner_text(),'92')

    def assert_result_visible(self):
        result=self.page.locator('#result')
        dimensions=result.evaluate("""e => ({overflow:getComputedStyle(e).textOverflow,
            width:e.clientWidth,scrollWidth:e.scrollWidth,height:e.clientHeight,scrollHeight:e.scrollHeight})""")
        self.assertNotEqual(dimensions['overflow'],'ellipsis')
        self.assertLessEqual(dimensions['scrollWidth'],dimensions['width']+1)
        self.assertLessEqual(dimensions['scrollHeight'],dimensions['height']+1)

    def test_scientific_result_shows_mantissa_and_exponent_after_equals(self):
        self.page.set_viewport_size({'width':360,'height':800})
        self.page.locator('#expr').focus()
        self.page.keyboard.type('387420489^9')
        self.key('=')
        self.assertEqual(self.page.locator('#result').inner_text(),'1.9662705048×10⁷⁷')
        self.assert_result_visible()
        self.page.locator('#result').click()
        self.assertEqual(self.page.evaluate('window.testClipboard'),'1.9662705048×10^77')

    def test_very_long_result_wraps_at_readable_size(self):
        self.page.set_viewport_size({'width':320,'height':640})
        self.page.locator('#expr').focus()
        self.page.keyboard.type('1.23456789012345+9.87654321098765i')
        self.key('=')
        self.assertEqual(self.page.locator('#result').inner_text().replace('\n',''),'1.23456789012345+9.87654321098765i')
        self.assert_result_visible()
        self.assertGreaterEqual(self.page.locator('#result').evaluate('e=>parseFloat(getComputedStyle(e).fontSize)'),20)

    def test_narrow_toolbar_does_not_overflow(self):
        self.page.set_viewport_size({'width':320,'height':640})
        right=self.page.locator('#curRight').bounding_box()
        self.assertLessEqual(right['x']+right['width'],320)
        self.enter('123'); self.page.locator('#editExprBtn').click()
        menu=self.page.locator('#editMenu').bounding_box()
        self.assertGreaterEqual(menu['x'],0); self.assertLessEqual(menu['x']+menu['width'],320)

    def test_copy_and_paste_fraction_preserves_boxes(self):
        self.enter('12'); self.key('frac'); self.key('3'); self.page.locator('#curRight').click(); self.enter('+4')
        self.page.locator('#editExprBtn').click(); self.page.locator('#editMenu [data-action="all"]').click()
        self.page.locator('#editMenu [data-action="copy"]').click()
        self.key('AC'); self.page.locator('#editExprBtn').click(); self.page.locator('#editMenu [data-action="paste"]').click()
        self.assertEqual(self.page.locator('#expr .frac').count(),1)
        self.key('='); self.assertEqual(self.page.locator('#result').inner_text(),'8')

    def test_fraction_selection_keeps_structure(self):
        self.enter('12'); self.key('frac'); self.key('3'); self.page.locator('#curRight').click(); self.enter('+4')
        self.page.locator('#expr').focus(); self.page.keyboard.press('Home'); self.page.keyboard.press('Shift+ArrowRight'); self.page.keyboard.press('Backspace')
        self.assertEqual(''.join(self.expr()),'+4')

if __name__ == '__main__': unittest.main()
