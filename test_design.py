"""Check actual CSS text tokens against their intended surfaces in both schemes."""
import re
import unittest
from pathlib import Path

def luminance(hex_color):
    rgb=[int(hex_color[i:i+2],16)/255 for i in (1,3,5)]
    linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    return sum(v*w for v,w in zip(linear,(.2126,.7152,.0722)))

def ratio(a,b):
    a,b=sorted((luminance(a),luminance(b)))
    return (b+.05)/(a+.05)

def contrast_results():
    css=(Path(__file__).parent/'web/style.css').read_text(encoding='utf-8')
    blocks=re.findall(r':root\{([^}]+)\}',css)
    results=[]
    for name,block in zip(('light','dark'),blocks):
        tokens=dict(re.findall(r'--([\w-]+):\s*(#[0-9a-fA-F]{3,6})',block))
        tokens={k:'#'+''.join(ch*2 for ch in v[1:]) if len(v)==4 else v for k,v in tokens.items()}
        for fg,bg in [('text','bg'),('text','card'),('text','neutral'),('muted','bg'),('muted','card'),('muted','neutral'),('accent','card'),('good','card'),('good','good-bg'),('bad','card'),('bad','bad-bg')]:
            results.append((name,fg+'/'+bg,ratio(tokens[fg],tokens[bg])))
        results.append((name,'white/fill',ratio('#ffffff',tokens['fill'])))
    return results

class DesignTests(unittest.TestCase):
    def test_text_contrast_both_appearances(self):
        rows=contrast_results()
        self.assertEqual(len(rows),24)
        for mode,pair,value in rows:
            with self.subTest(mode=mode,pair=pair):self.assertGreaterEqual(value,4.5)

if __name__=='__main__':
    for mode,pair,value in contrast_results():print(f'{mode:5} {pair:16} {value:.2f}:1')
