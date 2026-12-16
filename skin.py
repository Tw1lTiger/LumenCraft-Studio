"""Shared palette and hand-pixelled tools for the native editor."""
from functools import lru_cache
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor

# Primitives → semantic roles → component tokens (also used by QPainter).
COAL, STONE, IRON, SILVER = '#15161a', '#232428', '#34363c', '#4a4d55'
GRAPHITE, BLACK, WHITE, ASH, DUST = '#1a1b1e','#0e0f11','#e6e8ec','#9aa0aa','#5b606a'
EMERALD, REDSTONE, LAPIS, GOLD = '#2fbf5b','#d4372c','#3a6fe0','#f5c542'
GROUND, PANEL, FIELD, EDGE = GRAPHITE, STONE, COAL, IRON
INK, MUTED, ACCENT, PRIMARY, FOCUS, DANGER = WHITE, ASH, GOLD, EMERALD, LAPIS, REDSTONE
AXES = ['#ff7062', '#72dc89', '#75a7ff']
TRACK, FILL, HANDLE, SLOT, SHADOW = FIELD, PRIMARY, INK, PANEL, BLACK
TOKENS=dict(ground=GROUND,panel=PANEL,field=FIELD,edge=EDGE,silver=SILVER,
            accent=ACCENT,ink=INK,muted=MUTED,shadow=SHADOW,action=PRIMARY,
            focus=FOCUS,disabled=DUST,danger=DANGER,slot=SLOT)
STYLE = """
QWidget {background:@panel;color:@ink;font:13px 'Inter';selection-background-color:@focus;border-radius:0}
QWidget#base,QSplitter {background:@ground}
QLabel {background:transparent}
QLabel#heading {font:600 13px 'Inter'}
QLabel#minor {color:@muted;font-size:12px}
QLabel#brand {font:14px 'Press Start 2P'}
QLabel#section,QPushButton#fold {font:10px 'Press Start 2P';text-align:left;padding:2px 6px}
QLabel#section {background:@edge;min-height:24px}
QLabel#key {background:@edge;border:solid @shadow;border-width:0 2px 2px 0;padding:1px 5px;font:600 12px 'Inter'}
QLabel#line {background:@silver}
QLabel#scrub:hover {color:@accent}
QWidget#hud {background:rgba(21,22,26,225)}
QLabel#stats {background:rgba(21,22,26,200);padding:4px 8px;font:12px 'JetBrains Mono'}
QWidget#lightrow,QWidget#lightrow QLabel,QWidget#lightrow QPushButton {background:transparent}
QWidget#lightrow QPushButton:hover {background:@silver}
QMenuBar,QMenu,QTabWidget::pane,QListWidget,QScrollArea {background:@panel;border:0}
QMenuBar::item {padding:5px 10px;background:transparent}
QMenu::item {padding:6px 26px 6px 12px}
QMenu::item:selected,QMenuBar::item:selected {background:@edge}
QSplitter::handle {background:@shadow}
QSplitter::handle:hover {background:@focus}
QPushButton {background:@edge;border:2px solid @shadow;border-top-color:@silver;
 border-left-color:@silver;padding:0 6px;min-height:20px}
QPushButton#tool {padding:0 4px}
QPushButton#small {border-color:transparent;padding:0}
QPushButton#slot {background:@field;border-color:@silver;border-left-color:@shadow;border-top-color:@shadow;padding:2px}
QPushButton:hover,QPushButton#slot:hover,QPushButton#tool:hover,QPushButton#fold:hover {background:@silver}
QPushButton:focus,QPushButton#small:focus,QLineEdit:focus,QDoubleSpinBox:focus,QSpinBox:focus,QListWidget:focus {border-color:@focus}
QPushButton:checked,QPushButton#slot:checked,QPushButton#tool:checked {background:@slot;border:2px solid @ink}
QPushButton:pressed,QPushButton#slot:pressed {background:@field;border-top-color:@shadow;border-left-color:@shadow}
QPushButton#gold {font-weight:700;background:@action;color:@shadow;border-top-color:#72dc89;
 border-left-color:#72dc89;border-bottom-color:#156c37;padding:0 16px}
QPushButton#gold:hover {background:#72dc89}
QPushButton#gold:pressed {background:#279e50;border-top-color:#156c37}
QPushButton#delete:hover {background:@danger}
QLineEdit,QDoubleSpinBox,QSpinBox,QListWidget {background:@field;border:2px solid @edge;
 border-top-color:@shadow;border-left-color:@shadow;padding:0 4px;min-height:20px}
QDoubleSpinBox,QSpinBox,QPushButton#hex {font:13px 'JetBrains Mono'}
QLineEdit:hover,QDoubleSpinBox:hover,QSpinBox:hover {border-bottom-color:@muted}
QTabBar::tab {background:@ground;padding:6px 8px;color:@muted;border-bottom:2px solid @shadow}
QTabBar::tab:hover {color:@ink;background:@edge}
QTabBar::tab:selected {background:@panel;color:@ink;border-bottom:2px solid @ink}
QListWidget {outline:none;padding:0}
QListWidget::item {height:24px;padding:0 4px;border:2px solid transparent}
QListWidget::item:hover {background:@edge}
QListWidget::item:selected {background:@panel;color:@ink;border:2px solid @ink}
QCheckBox {min-height:24px;spacing:6px}
QCheckBox:hover,QCheckBox:focus {color:@accent}
QScrollBar:vertical {background:@panel;width:11px;margin:0}
QScrollBar::handle:vertical {background:@silver;min-height:30px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QToolTip {background:@field;color:@ink;border:1px solid @silver;padding:5px}
QWidget:disabled {color:@disabled}
QPushButton:disabled {background:@ground;border-color:@field}
"""
for key, value in TOKENS.items():
    STYLE = STYLE.replace('@'+key,value)

ART = {
 'world': ['..gggggggg..','.gGGGGGGGGg.','gGGggGGGgGGg','GGGGGGGGGGGG','gGGGggGGGGGg','bgGgbbgGgggb','bbgbbBbgbbBb','BbbbBbbbbbbb','bbBbbbBbBBbb','BbbBbbbbbbBb','bbbbbBbbBbbb','BBBBBBBBBBBB'],
 'lamp': ['....ssss....','...s....s...','...ssssss...','..SSSSSSSS..','..sAAAAAAs..','..sAWWWWAs..','..sAWWWWAs..','..sAWwwWAs..','..sAWWWWAs..','..sAAAAAAs..','.SSSSSSSSSS.','.ssssssssss.'],
 'spot': ['...SSSS.....','..SwwwwS....','.SwwwwwwS...','..SsssSSS...','...sSsAA....','...s..AWA...','..ss...AWWA.','..s....AWWWA','..s.....AWA.','..s.....AA..','.SSS........','sssss.......'],
 'window': ['............','.AAAAAAAAAA.','.AwwwwAwwwB.','.AwyywAwywB.','.AyywwAywwB.','.AAAAAAAAAB.','.AwwwwAwwwB.','.AwyywAwywB.','.AyywwAywwB.','.BBBBBBBBBB.','............','............'],
 'screen': ['............','SSSSSSSSSSSS','Syyyyyyyyyys','Sywwyyyyyyys','Syyyyyyyyyys','SyyyyyYYYYYs','SYYyyyyyYYys','ssssssssssss','.....SS.....','....ssss....','..SSSSSSSS..','............'],
 'move': ['.....ww.....','....wwww....','...wwwwww...','.....ww.....','.w...ww...w.','wwwwwwwwwwww','wwwwwwwwwwww','.w...ww...w.','.....ww.....','...wwwwww...','....wwww....','.....ww.....'],
 'target': ['.....ww.....','.....ww.....','..wwwwwwww..','..w......w..','..w......w..','www..AA..www','www..AA..www','..w......w..','..w......w..','..wwwwwwww..','.....ww.....','.....ww.....'],
 'snap': ['.rr......rr.','.rr......rr.','.rr......rr.','.ww......ww.','.ww......ww.','.rr......rr.','.rr......rr.','.rr......rr.','..rr....rr..','..rrrrrrrr..','...rrrrrr...','............'],
 'focus': ['wwww....wwww','w..........w','w..........w','w..........w','....AAAA....','....A..A....','....A..A....','....AAAA....','w..........w','w..........w','w..........w','wwww....wwww'],
 'eye': ['............','............','....wwww....','..ww....ww..','.w...yy...w.','w...yyyy...w','w...yyyy...w','.w...yy...w.','..ww....ww..','....wwww....','............','............'],
 'save': ['SSSSSSSSSS..','S..wwwww.SS.','S..wwwww..SS','S..wwwww..SS','S.........SS','SSSSSSSSSSSS','SSwwwwwwwwSS','SSwwwwwwwwSS','SSwwww..wwSS','SSwwww..wwSS','SSwwww..wwSS','ssssssssssss'],
 'open': ['............','AAAA........','AWWAAAAAAA..','AWWWWWWWWA..','ABBBBBBBBBBB','ABWWWWWWWWWB','ABWWWWWWWWWB','ABWWWWWWWWWB','ABWWWWWWWWB.','ABWWWWWWWWB.','BBBBBBBBBBB.','............'],
 'undo': ['............','....w.......','...ww.......','..www.......','.wwwwwwwww..','wwwwwwwwwww.','.wwww....www','..www.....ww','...ww.....ww','....w.....ww','.........ww.','............'],
 'copy': ['wwwwwwww....','w......w....','w......w....','w..wwwwwwww.','w..w......w.','w..w......w.','w..w......w.','wwww......w.','...w......w.','...w......w.','...wwwwwwww.','............'],
 'delete': ['....wwww....','..wwwwwwww..','.wwwwwwwwww.','............','..w.ww.w.w..','..w.ww.w.w..','..w.ww.w.w..','..w.ww.w.w..','..w.ww.w.w..','..w......w..','..wwwwwwww..','............'],
}
ART['rotate']=['....wwww....','..wwwwwwww..','.www....www.','.ww......ww.','ww.......ww.','ww.....wwwww','ww......www.','ww.......w..','.ww.........','.www....ww..','..wwwwwwww..','....wwww....']
ART['redo']=[line[::-1] for line in ART['undo']]
ART['chain']=['.......SSSS.','......SS..SS','.....SS....S','.....S..w..S','......ww..SS','.....ww..SS.','.SS.ww......','SS.ww..S....','S..w..SS....','S....SS.....','SS..SS......','.SSSS.......']
ART['scale']=['.......wwwww','.........www','........ww.w','.......ww..w','......ww...w','.....ww.....','....ww......','w..ww.......','w.ww........','www.........','wwwww.......','............']
KINDS=('lamp','spot','window','screen','sun','disc','fog','box')
ART['sun']=['.....AA.....','.A...AA...A.','..A......A..','....AAAA....','...AAAAAA...','AA.AAWWAA.AA','AA.AAWWAA.AA','...AAAAAA...','....AAAA....','..A......A..','.A...AA...A.','.....AA.....']
ART['disc']=['............']*2+['....AAAA....','..AAWWWWAA..','.AWWWWWWWWA.','AWWWWWWWWWWA','AWWWWWWWWWWA','.AAAAAAAAAA.','..ssssssss..','....ssss....']+['............']*2
ART['fog']=['............']*2+['....AAAA....','...AAAAAA...','.AAAAAAAAAA.','............','AAAAAAAAAAAA','............','.AAAAAAAAAA.','...AAAAAA...']+['............']*2
ART['box']=['...AAAAAAAAA','..A.......AA','.A.......A.A','AAAAAAAAAA.A','A........A.A','A.AAAAAA.A.A','A........A.A','A.AAAAAA.A.A','A........A.A','A........AA.','AAAAAAAAAA..','............']

ART['on']=['....gggg....','..gggggggg..','.gg......gg.','.g.......gg.','gg...gg...gg','gg..gggg..gg','gg..gggg..gg','gg...gg...gg','.gg......gg.','.gg......gg.','..gggggggg..','....gggg....']
ART['off']=[r.replace('g','s') for r in ART['on']]
ART['off'][4:8]=['ss........ss']*4
ART['closed']=['............']*4+['ww........ww','.ww......ww.','..wwwwwwww..','.ww..ww..ww.','.....ww.....']+['............']*3
ART['down']=['............']*4+['.wwwwwwwwww.','..wwwwwwww..','...wwwwww...','....wwww....','.....ww.....']+['............']*3
ART['right']=[''.join(c) for c in zip(*ART['down'])]
ART['zip']=['.....ss.....','.....ss.....','.....ss.....','..s..ss..s..','..ssssssss..','...ssssss...','....ssss....','.....ss.....','............','.ss......ss.','.ssssssssss.','.ssssssssss.']
@lru_cache(maxsize=128)
def icon(key, tint=ACCENT):
    colors=dict(w=INK,W='#fff4ae',A=tint,B='#a16129',s='#797e89',S='#bdc6cd',
                g='#69a73d',G='#9ad361',b='#a67551',y='#79d7ff',Y='#4899dd',r=AXES[0])
    colors['g']=PRIMARY if key=='on' else colors['g']
    colors['s']=SHADOW if key=='zip' else colors['s']
    result=QIcon()
    for scale in (1,2):
        pix=QPixmap(16*scale,16*scale)
        pix.fill(Qt.transparent)
        painter=QPainter(pix)
        pixels=[(i+2,j+2,c) for j,line in enumerate(ART[key]) for i,c in enumerate(line) if c!='.']
        for x,y,c in pixels:painter.fillRect((x-1)*scale,(y-1)*scale,3*scale,3*scale,QColor(SHADOW))
        for x,y,c in pixels:painter.fillRect(x*scale,y*scale,scale,scale,QColor(colors[c]))
        painter.end()
        result.addPixmap(pix)
    return result
