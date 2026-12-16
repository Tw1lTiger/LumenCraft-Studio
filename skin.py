"""Shared palette and hand-pixelled tools for the native editor."""
from functools import lru_cache
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor

COAL, STONE, IRON, SILVER = '#151618', '#222427', '#33363a', '#51555b'
GROUND, PANEL, FIELD, EDGE = STONE, '#1d1f21', COAL, IRON
INK, MUTED, ACCENT = '#f1f1ef', '#b9bec3', '#ffca68'
AXES = ['#ff6967', '#86e66a', '#63afff']
STYLE = """
QWidget {background:@ground;color:@ink;font:13px 'Segoe UI';selection-background-color:#655132}
QLabel {background:transparent}
QLabel#heading {font:600 14px 'Segoe UI';color:@ink}
QLabel#minor {color:@muted;font-size:12px}
QLabel#brand {font:700 16px 'Segoe UI'}
QLabel#section {background:@edge;padding:5px 9px;font-weight:600}
QMenuBar,QMenu,QTabWidget::pane,QListWidget,QScrollArea {background:@panel;border:0}
QMenuBar::item {padding:5px 10px;background:transparent}
QMenu::item {padding:6px 26px 6px 12px}
QMenu::item:selected,QMenuBar::item:selected {background:@edge}
QSplitter::handle {background:@field}
QPushButton {background:@edge;border:1px solid @field;border-top:2px solid @silver;
 border-left:2px solid #45494e;border-bottom:2px solid #101113;padding:4px 8px;min-height:17px}
QPushButton#tool {background:transparent;border:1px solid transparent;padding:4px 6px}
QPushButton:hover,QPushButton#tool:hover,QListWidget::item:hover {background:#43474c}
QPushButton:checked,QPushButton#tool:checked,QPushButton:pressed {
 background:@field;border:1px solid @field;border-bottom:1px solid @accent;color:@accent}
QPushButton#gold {font-weight:700;background:#98ce74;color:#122312;border-top:2px solid #c2eb9e;
 border-left:2px solid #b8df8b;border-bottom:3px solid #50743e;padding:6px 14px}
QPushButton#gold:hover {background:#b6df87}
QPushButton#gold:pressed {background:#87b75c;border-top-color:#56713a}
QPushButton:focus,QLineEdit:focus,QDoubleSpinBox:focus,QSpinBox:focus {border-bottom:1px solid @accent}
QLineEdit,QDoubleSpinBox,QSpinBox {background:@field;border:1px solid #111213;
 border-bottom:1px solid #494b50;padding:4px 6px;min-height:17px}
QDoubleSpinBox,QSpinBox {font:14px 'Consolas'}
QTabBar::tab {background:@panel;border-bottom:1px solid @edge;padding:7px 13px;color:@muted}
QTabBar::tab:selected {background:@ground;border-bottom-color:@accent;color:@ink}
QListWidget {outline:none;padding:3px}
QListWidget::item {padding:4px 7px;border-bottom:1px solid transparent}
QListWidget::item:selected {background:#393a3c;color:@ink;border-bottom:1px solid @accent}
QSlider::groove:horizontal {height:5px;background:@field}
QSlider::sub-page:horizontal {background:#a3a9ae}
QSlider::handle:horizontal {background:#dedede;width:9px;margin:-5px 0;border:1px solid #101010}
QSlider::handle:horizontal:hover {background:@accent}
QScrollBar:vertical {background:@panel;width:11px;margin:0}
QScrollBar::handle:vertical {background:@silver;min-height:30px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QToolTip {background:@field;color:@ink;border:1px solid @silver;padding:5px}
QWidget:disabled {color:#94979b}
"""
for key, value in dict(ground=GROUND,panel=PANEL,field=FIELD,edge=EDGE,silver=SILVER,
                       accent=ACCENT,ink=INK,muted=MUTED).items():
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
KINDS=('lamp','spot','window','screen')

@lru_cache(maxsize=80)
def icon(key, tint=ACCENT):
    colors=dict(w=INK,W='#fff4ae',A=tint,B='#a16129',s='#797e89',S='#bdc6cd',
                g='#69a73d',G='#9ad361',b='#a67551',y='#79d7ff',Y='#4899dd',r=AXES[0])
    pix=QPixmap(24,24)
    pix.fill(Qt.transparent)
    painter=QPainter(pix)
    for j,line in enumerate(ART[key]):
        for i,c in enumerate(line):
            if c!='.':painter.fillRect(i*2,j*2,2,2,QColor(colors[c]))
    painter.end()
    return QIcon(pix)
