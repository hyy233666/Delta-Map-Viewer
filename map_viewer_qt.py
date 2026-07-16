#!/usr/bin/env python3
"""
三角洲行动 全面战场地图查看器 v5.9 (PySide6 版)
基于 PySide6 + QGraphicsView，高度复刻官方 df.qq.com UI 界面
v5.9: 保存/读取系统 — .dfsave 存档格式，跨地图完美还原
"""

import sys, os, re, json, math
from pathlib import Path
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QGraphicsView, QGraphicsScene,
    QGraphicsPixmapItem, QGraphicsEllipseItem, QGraphicsPolygonItem,
    QGraphicsItemGroup, QGraphicsTextItem, QGraphicsItem, QGraphicsObject, QGraphicsLineItem,
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QScrollArea,
    QMenu, QLayout, QInputDialog, QLineEdit, QMessageBox, QGraphicsPathItem,
    QFileDialog, QDialog,
    QPinchGesture, QGestureEvent, QTapAndHoldGesture,
)
from PySide6.QtCore import (
    Qt, QRectF, QPointF, QTimer, Signal, QRect, QSize, QPoint, QMimeData, QDateTime, QStandardPaths,
    QEvent,
)
from PySide6.QtGui import (
    QIcon, QPixmap, QImage, QImageReader, QPainter, QPen, QBrush, QColor,
    QWheelEvent, QPolygonF, QDrag, QPainterPath, QPainterPathStroker,
)

# ============================================================
# 路径配置 (移动端/全打包架构)
# ============================================================
# 1. 只读资源目录 (直接指向打包在 APK 内的 Python 脚本所在目录)
ROOT_DIR = Path(__file__).parent
DATA_DIR = ROOT_DIR / "df_maps"

CONFIG_DIR = DATA_DIR / "config"
ICONS_DIR = DATA_DIR / "icons"
MAPS_DIR = DATA_DIR / "maps"  # 地图现在也和代码打包在一起了

# 2. 读写数据目录 (获取安卓分配给 APP 的私有存储空间，用于保存截图和存档)
app_data_path = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
if not app_data_path:
    app_data_path = str(ROOT_DIR)  # 兜底逻辑

USER_DATA_DIR = Path(app_data_path)

# 3. 平台检测 (用于触控 vs 鼠标交互切换)
IS_ANDROID = hasattr(sys, 'getandroidapilevel') or 'ANDROID_ARGUMENT' in os.environ or 'ANDROID_DATA' in os.environ

# 4. 全局 UI 缩放系数 (移动端高 DPI 适配)
UI_SCALE = 1.8 if IS_ANDROID else 1.0

def S(value):
    """将设计稿像素值按平台 DPI 缩放"""
    return int(value * UI_SCALE)

MAP_LIST = [
    ("pc","攀升","map_pc"), ("ljd","临界点","map_ljd_pc"),
    ("gc","贯穿","map_gc"), ("jq","烬区","map_jq"),
    ("qhz","堑壕战","map_qhz"), ("df","刀锋","map_df"),
    ("dg","断轨","map_dg"), ("hdz","风暴眼","map_hdz"),
    ("jzt","金字塔","map_jzt"), ("dc","断层","map_dc"),
    ("yz","余震","map_yz"), ("wmsyh","乌姆斯运河","map_wmsyh"),
    ("dsc","克劳狄斗兽场","map_dsc"),
]

# ============================================================
# 配色
# ============================================================
C = {
    'bg': '#0e1112', 'bg2': '#10181c', 'bg3': '#191e21',
    'border': '#2f3233', 'hover': '#2f3233',
    'text': '#9a9b9b', 'text_dim': '#586669', 'text_bright': '#eaebeb',
    'gold': '#EECF79', 'red': '#FF3333', 'green': '#00E676',
    'white': '#FFFFFF',
}

# 全局公用 QMenu 样式表（消除 5 处硬编码重复）
MENU_STYLESHEET = f"""
    QMenu {{ background-color: {C['bg3']}; color: {C['text_bright']}; border: 1px solid {C['border']}; border-radius: 4px; padding: 4px; }}
    QMenu::item {{ background-color: transparent; padding: 6px 20px; border-radius: 2px; }}
    QMenu::item:selected {{ background-color: {C['hover']}; color: white; }}
"""

# ============================================================
# 小队配置
# ============================================================
INITIAL_SQUADS = [
    ("A", "Alpha",   "#FF3333"),   # 红
    ("B", "Bravo",   "#3366FF"),   # 蓝
    ("C", "Charlie", "#FFCC00"),   # 黄
    ("D", "Delta",   "#00E676"),   # 绿
    ("E", "Echo",    "#9C27B0"),   # 紫
]

EXTRA_COLORS = [
    "#FF6600", "#00FFFF", "#FF1493", "#8B4513", "#0033CC",
    "#7FFF00", "#FFC107", "#00B0FF", "#E040FB", "#BDBDBD",
]


# ============================================================
# 自定义组件：地图标记的详细部署文本框 (自适应大小，80%透明度)
# ============================================================
class DeployDetailTextItem(QGraphicsTextItem):
    """动态居中顶置 — 黑底半透 + 加粗白实线 + 圆角 + 垂直引线锚定图标
    v5.3: 脱离父级绑定，作为场景独立顶层项 — ZValue 全局生效，永不被他物遮挡"""

    def __init__(self, target_marker):
        super().__init__(None)  # 关键：传入 None，脱离父子关系，成为独立的顶层项
        self.target_marker = target_marker
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setDefaultTextColor(QColor(255, 255, 255))

        font = self.font()
        font.setPointSize(14)
        font.setBold(True)
        self.setFont(font)

        self.setTextWidth(180)  # 约 10 汉字宽度，超长自动换行

        self.document().setDocumentMargin(12)
        self.setZValue(9999)  # 全局场景 Z 轴高度，确保压在所有内容上方

        self.document().contentsChanged.connect(self._adjust_position)

    def _adjust_position(self):
        """动态计算全局坐标，引线圆点始终锚定在目标图标正上方"""
        if not self.target_marker:
            return

        base_rect = super().boundingRect()
        w = base_rect.width()
        h = base_rect.height()

        # 获取目标图标的场景中心坐标
        t_pos = self.target_marker.pos()

        # 将文本框移动到全局计算位置（圆点锚定在图标顶部 -24）
        self.setPos(t_pos.x() - w / 2, t_pos.y() - 24 - (h + 25))

    def boundingRect(self):
        rect = super().boundingRect()
        rect.setBottom(rect.bottom() + 45)
        rect.setLeft(rect.left() - 6)
        rect.setRight(rect.right() + 6)
        rect.setTop(rect.top() - 6)
        return rect

    def shape(self):
        path = QPainterPath()
        path.addRect(self.boundingRect())
        return path

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.setBrush(QBrush(QColor(0, 0, 0, 128)))

        pen = QPen(QColor(255, 255, 255), 3, Qt.PenStyle.SolidLine)
        pen.setCosmetic(True)
        painter.setPen(pen)

        base_rect = super().boundingRect()
        w = int(base_rect.width())
        h = int(base_rect.height())

        # 圆角矩形（10px 半径）
        path = QPainterPath()
        path.addRoundedRect(base_rect, 10, 10)

        # 垂直引线 + 末端圆点
        mid_x = w / 2
        tail = QPainterPath()
        tail.moveTo(mid_x, h)
        tail.lineTo(mid_x, h + 25)
        tail.addEllipse(mid_x - 4, h + 25, 8, 8)

        painter.drawPath(path.united(tail))
        super().paint(painter, option, widget)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if not self.toPlainText().strip():
            self.hide()
        view = self.scene().views()[0] if self.scene() and self.scene().views() else None
        if view and hasattr(view, 'deployment_changed'):
            view.deployment_changed.emit()

    def contextMenuEvent(self, event):
        menu = QMenu()
        menu.setStyleSheet(MENU_STYLESHEET)
        del_action = menu.addAction("删除")
        action = menu.exec(event.screenPos())
        menu.deleteLater()
        if action == del_action:
            if hasattr(self, 'target_marker') and self.target_marker:
                self.target_marker.detail_item = None
            if self.scene():
                view = self.scene().views()[0] if self.scene().views() else None
                self.scene().removeItem(self)
                if view and hasattr(view, 'deployment_changed'):
                    view.deployment_changed.emit()


# ============================================================
# 自定义组件：地图空白处的独立悬浮文本框 (可拖拽，无引线)
# ============================================================
class FloatingTextItem(QGraphicsTextItem):
    def __init__(self):
        super().__init__(None)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)

        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setDefaultTextColor(QColor(255, 255, 255))

        font = self.font()
        font.setPointSize(14)
        font.setBold(True)
        self.setFont(font)

        self.setTextWidth(180)
        self.document().setDocumentMargin(12)
        self.setZValue(9999)

    def boundingRect(self):
        rect = super().boundingRect()
        rect.setLeft(rect.left() - 6)
        rect.setRight(rect.right() + 6)
        rect.setTop(rect.top() - 6)
        rect.setBottom(rect.bottom() + 6)
        return rect

    def shape(self):
        path = QPainterPath()
        path.addRect(self.boundingRect())
        return path

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QBrush(QColor(0, 0, 0, 128)))

        border_color = QColor(C['gold']) if self.isSelected() else QColor(255, 255, 255)
        pen = QPen(border_color, 3, Qt.PenStyle.SolidLine)
        pen.setCosmetic(True)
        painter.setPen(pen)

        base_rect = super().boundingRect()
        path = QPainterPath()
        path.addRoundedRect(base_rect, 10, 10)
        painter.drawPath(path)
        super().paint(painter, option, widget)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if not self.toPlainText().strip():
            if self.scene():
                self.scene().removeItem(self)
        view = self.scene().views()[0] if self.scene() and self.scene().views() else None
        if view and hasattr(view, 'deployment_changed'):
            view.deployment_changed.emit()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        view = self.scene().views()[0] if self.scene() and self.scene().views() else None
        if view and hasattr(view, 'deployment_changed'):
            view.deployment_changed.emit()

    def contextMenuEvent(self, event):
        menu = QMenu()
        menu.setStyleSheet(MENU_STYLESHEET)
        del_action = menu.addAction("删除")
        action = menu.exec(event.screenPos())
        menu.deleteLater()
        if action == del_action:
            if self.scene():
                view = self.scene().views()[0] if self.scene().views() else None
                self.scene().removeItem(self)
                if view and hasattr(view, 'deployment_changed'):
                    view.deployment_changed.emit()


# ============================================================
# 自定义组件：侧边栏可拖拽的小队图标
# ============================================================
class DraggableSquadIcon(QLabel):
    def __init__(self, letter, color, parent=None):
        super().__init__(parent)
        self.letter = letter
        self.color = color
        self.setFixedSize(40, 40)  # ~1.33x origin
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(f"""
            background-color: {color};
            color: white;
            font-weight: bold;
            font-size: 20px;
            border-radius: 20px;
        """)
        self.setText(letter)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_position = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if IS_ANDROID:
            return  # 移动端屏蔽原生 QDrag，全靠纯点击触发装备画笔
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        if (event.position().toPoint() - self.drag_start_position).manhattanLength() < QApplication.startDragDistance():
            return

        drag = QDrag(self)
        mime_data = QMimeData()
        mime_data.setText(f"squad:{self.letter}:{self.color}")
        drag.setMimeData(mime_data)

        # QPainter 手绘纯净圆形 Pixmap
        size = 40
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QBrush(QColor(self.color)))
        painter.setPen(QPen(Qt.GlobalColor.white, 2))
        painter.drawEllipse(2, 2, size - 4, size - 4)

        # 绘制文字
        painter.setPen(Qt.GlobalColor.white)
        font = painter.font()
        font.setBold(True)
        font.setPointSize(16)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, self.letter)
        painter.end()

        drag.setPixmap(pixmap)
        drag.setHotSpot(QPoint(size // 2, size // 2))

        drag.exec(Qt.DropAction.CopyAction)

    def mouseReleaseEvent(self, event):
        """左键点击：直接装备为当前画笔（无需拖拽）"""
        if event.button() == Qt.MouseButton.LeftButton:
            main_window = self.window()
            if hasattr(main_window, 'map_view'):
                main_window.map_view.set_brush(('squad', self.letter, self.color))
        super().mouseReleaseEvent(event)


# ============================================================
# 自定义组件：侧边栏载具图标 (纯图标 + ToolTip 悬浮中文提示)
# ============================================================
_VEHICLE_NAME_MAP = {
    "aakfc": "防空车",
    "aav":   "AAV两栖突击车",
    "bzc":   "步战车",
    "cfz":   "冲锋艇",
    "f45":   "F-45A 战斗机",
    "lstjp": "轮式突击炮",
    "qxtk":  "轻型坦克",
    "tjc":   "突击车",
    "tjzsj": "突击直升机",
    "zczsj": "侦察直升机",
    "zztk":  "主战坦克",
}


class DeployVehicleIcon(QLabel):
    """载具部署图标：支持拖拽到地图 + ToolTip 悬浮中文提示"""

    def __init__(self, icon_key, pixmap, zh_name, parent=None):
        super().__init__(parent)
        self.icon_key = icon_key
        self.zh_name = zh_name
        self.setFixedSize(54, 54)  # ~1.33x origin
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 显式激活悬浮提示
        self.setToolTip(zh_name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        # 核心修复：QToolTip 强制白字深底，深色模式下不再黑字黑底
        self.setStyleSheet(
            "QToolTip {"
            f"  background-color: {C['bg3']};"
            f"  color: {C['text_bright']};"
            f"  border: 1px solid {C['border']};"
            "   font-size: 14px;"
            "   padding: 4px;"
            "}"
            "QLabel {"
            f"  background-color: {C['bg3']};"
            f"  border: 1px solid {C['border']};"
            "   border-radius: 6px;"
            "}"
            "QLabel:hover {"
            f"  border: 1px solid {C['text_dim']};"
            f"  background-color: {C['hover']};"
            "}"
        )

        scaled = pixmap.scaled(
            42, 42,  # ~1.33x origin
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )
        self.setPixmap(scaled)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_position = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if IS_ANDROID:
            return  # 移动端屏蔽原生 QDrag，全靠纯点击触发装备画笔
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        if (event.position().toPoint() - self.drag_start_position).manhattanLength() < QApplication.startDragDistance():
            return

        drag = QDrag(self)
        mime_data = QMimeData()
        mime_data.setText(f"vehicle:{self.icon_key}:{self.zh_name}")
        drag.setMimeData(mime_data)

        drag_pixmap = self.pixmap()
        drag.setPixmap(drag_pixmap)
        drag.setHotSpot(QPoint(drag_pixmap.width() // 2, drag_pixmap.height() // 2))
        drag.exec(Qt.DropAction.CopyAction)

    def mouseReleaseEvent(self, event):
        """左键点击：直接装备为当前画笔（无需拖拽）"""
        if event.button() == Qt.MouseButton.LeftButton:
            main_window = self.window()
            if hasattr(main_window, 'map_view'):
                main_window.map_view.set_brush(('vehicle', self.icon_key, self.zh_name))
        super().mouseReleaseEvent(event)


# ============================================================
# 自定义组件：地图标记基类 (提取公共交互、右键菜单和文本框逻辑)
# ============================================================
class BaseMapMarker(QGraphicsObject):
    def __init__(self):
        super().__init__()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setZValue(100)

        # 公共属性
        self.connected_lines = []
        self.prev_node = None
        self.next_node = None
        self.detail_item = None

    def get_brush_data(self):
        """子类重写：返回画笔元组 (类型, 标识, 颜色/名称)"""
        return None

    def get_marker_id(self):
        """子类重写：返回连线记忆 ID (工事无连线则返回 None)"""
        return None

    def mousePressEvent(self, event):
        """统一左键点击激活当前画笔"""
        if event.button() == Qt.MouseButton.LeftButton:
            view = self.scene().views()[0] if self.scene() else None
            if view:
                view.set_brush(self.get_brush_data())

            # ── 移动端：标记物长按唤出操作菜单（原右键菜单）──
            if IS_ANDROID:
                if hasattr(self, '_marker_long_press') and self._marker_long_press.isActive():
                    self._marker_long_press.stop()
                    self._marker_long_press.deleteLater()
                self._marker_long_press = QTimer()
                self._marker_long_press.setSingleShot(True)
                self._marker_long_press.timeout.connect(lambda: self.contextMenuEvent(event))
                self._marker_long_press.start(500)

        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        """统一合并后的右键菜单"""
        menu = QMenu()
        menu.setStyleSheet(MENU_STYLESHEET)
        select_action = menu.addAction("选定为起点")
        detail_action = menu.addAction("详细部署")
        del_action = menu.addAction("删除部署")
        action = menu.exec(event.screenPos())
        menu.deleteLater()
        if action == select_action:
            view = self.scene().views()[0] if self.scene() else None
            if view:
                view.set_brush(self.get_brush_data())
                marker_id = self.get_marker_id()
                if marker_id:
                    view.last_brush_markers[marker_id] = self
        elif action == detail_action:
            self.show_detail_input()
        elif action == del_action:
            view = self.scene().views()[0] if self.scene() else None
            if view and hasattr(view, 'delete_marker'):
                view.delete_marker(self)

    def show_detail_input(self):
        """统一详情文本框的弹出"""
        if not self.detail_item:
            self.detail_item = DeployDetailTextItem(self)
            if self.scene():
                self.scene().addItem(self.detail_item)
            self.detail_item._adjust_position()
        self.detail_item.show()
        if self.scene():
            self.scene().setFocusItem(self.detail_item)

    def mouseReleaseEvent(self, event):
        # 移动端：提前松手取消长按菜单弹出
        if hasattr(self, '_marker_long_press') and self._marker_long_press.isActive():
            self._marker_long_press.stop()

        super().mouseReleaseEvent(event)
        view = self.scene().views()[0] if self.scene() and self.scene().views() else None
        if view and hasattr(view, 'deployment_changed'):
            view.deployment_changed.emit()


# ============================================================
# 自定义组件：地图上的小队标记（圆 + 白色字母）
# ============================================================
class SquadMarkerItem(BaseMapMarker):
    def __init__(self, letter, color):
        super().__init__()
        self.letter = letter
        self.color = color

    def get_brush_data(self):
        return ('squad', self.letter, self.color)

    def get_marker_id(self):
        return f"squad_{self.letter}"

    def boundingRect(self):
        return QRectF(-22, -22, 44, 44)  # ~1.33x origin

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # 绘制背景圆
        painter.setBrush(QBrush(QColor(self.color)))
        painter.setPen(QPen(QColor(C['white']), 2.5))
        painter.drawEllipse(-20, -20, 40, 40)  # ~1.33x origin

        # 绘制文字
        painter.setPen(Qt.GlobalColor.white)
        font = painter.font()
        font.setPointSize(16)  # ~1.33x origin
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(self.boundingRect(), Qt.AlignmentFlag.AlignCenter, self.letter)

    def itemChange(self, change, value):
        # 图标位置变化时，同步更新所有相连的线
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for conn in self.connected_lines:
                line = conn['line']
                current = line.line()
                if conn['is_start']:
                    line.setLine(value.x(), value.y(), current.x2(), current.y2())
                else:
                    line.setLine(current.x1(), current.y1(), value.x(), value.y())
            # 同步更新脱离父级的独立文本框位置
            if self.detail_item and self.detail_item.isVisible():
                self.detail_item._adjust_position()
        return super().itemChange(change, value)


# ============================================================
# 自定义组件：地图上的载具标记
# ============================================================
class VehicleMarkerItem(BaseMapMarker):
    def __init__(self, icon_key, zh_name):
        super().__init__()
        self.icon_key = icon_key
        self.zh_name = zh_name
        self.pixmap = _find_icon(icon_key) or QPixmap()

    def get_brush_data(self):
        return ('vehicle', self.icon_key, self.zh_name)

    def get_marker_id(self):
        return f"vehicle_{self.icon_key}"

    def boundingRect(self):
        return QRectF(-24, -24, 48, 48)  # 圆 44 + 边距 4

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # 深色底板 + 白色边框
        painter.setBrush(QBrush(QColor(C['bg3'])))
        painter.setPen(QPen(QColor(C['white']), 2))
        painter.drawEllipse(-22, -22, 44, 44)  # ~1.33x origin

        if not self.pixmap.isNull():
            scaled = self.pixmap.scaled(
                32, 32,  # ~1.33x origin
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            painter.drawPixmap(-16, -16, scaled)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for conn in self.connected_lines:
                line = conn['line']
                current = line.line()
                if conn['is_start']:
                    line.setLine(value.x(), value.y(), current.x2(), current.y2())
                else:
                    line.setLine(current.x1(), current.y1(), value.x(), value.y())
            # 同步更新脱离父级的独立文本框位置
            if self.detail_item and self.detail_item.isVisible():
                self.detail_item._adjust_position()
        return super().itemChange(change, value)


# ============================================================
# 自定义组件：侧边栏工事图标 (单次拖拽，无画笔/连线)
# ============================================================
class DeployFortIcon(QLabel):
    def __init__(self, icon_key, pixmap, zh_name, parent=None):
        super().__init__(parent)
        self.icon_key = icon_key
        self.zh_name = zh_name
        self.setFixedSize(54, 54)  # 与载具一致
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.setToolTip(zh_name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.setStyleSheet(
            "QToolTip {"
            f"  background-color: {C['bg3']};"
            f"  color: {C['text_bright']};"
            f"  border: 1px solid {C['border']};"
            "   font-size: 14px;"
            "   padding: 4px;"
            "}"
            "QLabel {"
            f"  background-color: {C['bg3']};"
            f"  border: 1px solid {C['border']};"
            "   border-radius: 6px;"
            "}"
            "QLabel:hover {"
            f"  border: 1px solid {C['text_dim']};"
            f"  background-color: {C['hover']};"
            "}"
        )

        scaled = pixmap.scaled(
            42, 42,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )
        self.setPixmap(scaled)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_position = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if IS_ANDROID:
            return  # 移动端屏蔽原生 QDrag，全靠纯点击触发装备画笔
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        if (event.position().toPoint() - self.drag_start_position).manhattanLength() < QApplication.startDragDistance():
            return

        drag = QDrag(self)
        mime_data = QMimeData()
        mime_data.setText(f"fort:{self.icon_key}:{self.zh_name}")
        drag.setMimeData(mime_data)

        drag_pixmap = self.pixmap()
        drag.setPixmap(drag_pixmap)
        drag.setHotSpot(QPoint(drag_pixmap.width() // 2, drag_pixmap.height() // 2))
        drag.exec(Qt.DropAction.CopyAction)

    def mouseReleaseEvent(self, event):
        """左键点击：直接装备为当前画笔（无需拖拽）"""
        if event.button() == Qt.MouseButton.LeftButton:
            main_window = self.window()
            if hasattr(main_window, 'map_view'):
                main_window.map_view.set_brush(('fort', self.icon_key, self.zh_name))
        super().mouseReleaseEvent(event)


# ============================================================
# 自定义组件：地图上的工事标记 (无连线同步，无画笔激活)
# ============================================================
class FortMarkerItem(BaseMapMarker):
    def __init__(self, icon_key, zh_name):
        super().__init__()
        self.icon_key = icon_key
        self.zh_name = zh_name
        self.pixmap = _find_icon(icon_key) or QPixmap()
        self._prepare_pixmaps()

    def get_brush_data(self):
        return ('fort', self.icon_key, self.zh_name)

    def get_marker_id(self):
        return None  # 工事没有连线记忆功能

    def _prepare_pixmaps(self):
        if self.pixmap.isNull():
            self.final_pixmap = QPixmap()
            return

        icon_size = 40
        # 1. 缩放原图为 QImage，像素级读取
        scaled_img = self.pixmap.scaled(
            icon_size, icon_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        ).toImage()

        # 2. 纯绿实心剪影：alpha > 100 才算实体，半透明的全丢
        silhouette = QImage(icon_size, icon_size, QImage.Format.Format_ARGB32)
        silhouette.fill(Qt.GlobalColor.transparent)

        green_rgba = QColor(C['green']).rgba()
        for y in range(icon_size):
            for x in range(icon_size):
                if scaled_img.pixelColor(x, y).alpha() > 100:
                    silhouette.setPixel(x, y, green_rgba)

        # 3. 48×48 画布，预留描边偏移空间
        canvas_size = 48
        final_image = QImage(canvas_size, canvas_size, QImage.Format.Format_ARGB32)
        final_image.fill(Qt.GlobalColor.transparent)

        painter = QPainter(final_image)
        ox = (canvas_size - icon_size) // 2  # 4
        oy = ox

        # 4. 多方向偏移绘制剪影 → 描边
        t = 2
        offsets = [
            (-t, 0), (t, 0), (0, -t), (0, t),
            (-t, -t), (t, t), (-t, t), (t, -t),
            (-1, 0), (1, 0), (0, -1), (0, 1),
            (-1, -1), (1, 1), (-1, 1), (1, -1),
        ]
        for dx, dy in offsets:
            painter.drawImage(ox + dx, oy + dy, silhouette)

        # 5. 居中覆盖彩色原图，遮住内部绿色只留轮廓
        painter.drawImage(ox, oy, scaled_img)
        painter.end()

        self.final_pixmap = QPixmap.fromImage(final_image)

    def boundingRect(self):
        return QRectF(-24, -24, 48, 48)

    def paint(self, painter, option, widget=None):
        if hasattr(self, 'final_pixmap') and not self.final_pixmap.isNull():
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(-24, -24, self.final_pixmap)

    def itemChange(self, change, value):
        """工事标记拖拽时同步更新脱离父级的独立文本框位置"""
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            if self.detail_item and self.detail_item.isVisible():
                self.detail_item._adjust_position()
        return super().itemChange(change, value)


# ============================================================
# 自定义组件：画笔详细设置悬浮窗 (左上角弹出，可拖拽)
# ============================================================
class PenSettingsWidget(QFrame):
    def __init__(self, map_view, parent=None):
        super().__init__(parent)
        self.map_view = map_view
        self.current_color = C['red']
        self.current_width = 3
        self._dragging = False
        self._drag_offset = QPoint()

        self.setFixedWidth(200)
        self.setStyleSheet(f"""
            PenSettingsWidget {{
                background-color: rgba(16, 24, 28, 220);
                border: 1px solid {C['border']};
                border-radius: 8px;
            }}
            QLabel {{ color: {C['text_bright']}; border: none; background: transparent; font-weight: bold; font-size: 13px; }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(12)

        # 头部：标题与关闭按钮（可拖拽区域）
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        self.lbl_title = QLabel("画笔设置")
        self.lbl_title.setCursor(Qt.CursorShape.OpenHandCursor)
        btn_close = QPushButton("×")
        btn_close.setFixedSize(20, 20)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setStyleSheet(f"""
            QPushButton {{ color: {C['text_dim']}; background: transparent; border: none; font-size: 18px; font-weight: bold; }}
            QPushButton:hover {{ color: {C['red']}; }}
        """)
        btn_close.clicked.connect(self._deactivate)
        header_layout.addWidget(self.lbl_title)
        header_layout.addStretch()
        header_layout.addWidget(btn_close)
        layout.addLayout(header_layout)

        # 颜色选择区
        layout.addWidget(QLabel("画笔颜色:"))
        color_container = QWidget()
        color_container.setStyleSheet("background:transparent;")
        self.color_layout = FlowLayout(color_container, margin=0, spacing=8)
        colors = [
            ("红色", C['red']), ("绿色", C['green']), ("黄色", C['gold']),
            ("蓝色", "#3366FF"), ("紫色", "#9C27B0"), ("白色", C['white'])
        ]
        self.color_btns = []
        for name, hx in colors:
            btn = QPushButton()
            btn.setFixedSize(24, 24)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(name)
            btn.color_hex = hx
            btn.clicked.connect(lambda checked, c=hx: self._set_color(c))
            self.color_layout.addWidget(btn)
            self.color_btns.append(btn)
        layout.addWidget(color_container)

        # 粗细选择区
        layout.addWidget(QLabel("画笔粗细:"))
        width_layout = QHBoxLayout()
        width_layout.setContentsMargins(0, 0, 0, 0)
        self.width_btns = []
        widths = [("细", 2), ("中", 4), ("粗", 8)]
        for name, w in widths:
            btn = QPushButton(name)
            btn.setFixedSize(40, 26)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.width_val = w
            btn.clicked.connect(lambda checked, wv=w: self._set_width(wv))
            width_layout.addWidget(btn)
            self.width_btns.append(btn)
        width_layout.addStretch()
        layout.addLayout(width_layout)

        self._update_ui()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_offset = event.position().toPoint()
            self.lbl_title.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            new_pos = self.mapToParent(event.position().toPoint() - self._drag_offset)
            self.move(new_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self._user_dragged = True
            self.lbl_title.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)

    def _deactivate(self):
        self._user_dragged = False
        self.hide()
        if hasattr(self.map_view, 'set_brush'):
            self.map_view.set_brush(None)

    def _set_color(self, c):
        self.current_color = c
        self._update_ui()
        self._apply_brush()

    def _set_width(self, w):
        self.current_width = w
        self._update_ui()
        self._apply_brush()

    def _update_ui(self):
        for btn in self.color_btns:
            if btn.color_hex == self.current_color:
                btn.setStyleSheet(f"background-color: {btn.color_hex}; border: 2px solid {C['white']}; border-radius: 12px;")
            else:
                btn.setStyleSheet(f"background-color: {btn.color_hex}; border: 2px solid transparent; border-radius: 12px;")
        for btn in self.width_btns:
            if btn.width_val == self.current_width:
                btn.setStyleSheet(f"background-color: {C['gold']}; color: {C['bg']}; border: none; border-radius: 4px; font-weight: bold;")
            else:
                btn.setStyleSheet(f"background-color: {C['bg2']}; color: {C['text_bright']}; border: 1px solid {C['border']}; border-radius: 4px;")

    def _apply_brush(self):
        self.map_view.set_brush(('freehand', self.current_color, self.current_width))


# ============================================================
# 自定义组件：地图上的手绘轨迹线
# ============================================================
class FreehandPathItem(QGraphicsPathItem):
    def __init__(self, path, color, width=3):
        super().__init__(path)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)

        pen = QPen(QColor(color), width, Qt.PenStyle.SolidLine)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        self.setPen(pen)
        self.setZValue(88)

    def shape(self):
        ps = QPainterPathStroker()
        ps.setWidth(15)
        ps.setCapStyle(Qt.PenCapStyle.RoundCap)
        ps.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return ps.createStroke(self.path())

    def contextMenuEvent(self, event):
        menu = QMenu()
        menu.setStyleSheet(MENU_STYLESHEET)
        del_action = menu.addAction("删除绘制")
        action = menu.exec(event.screenPos())
        menu.deleteLater()
        if action == del_action:
            if self.scene():
                view = self.scene().views()[0] if self.scene().views() else None
                self.scene().removeItem(self)
                if view and hasattr(view, 'deployment_changed'):
                    view.deployment_changed.emit()


# ============================================================
# 自定义组件：地图上的箭头标记
# ============================================================
class ArrowPathItem(QGraphicsPathItem):
    def __init__(self, start_pos, color, width=4):
        super().__init__()
        self.start_pos = start_pos
        self.end_pos = start_pos
        self.color = color
        self.pen_width = width
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(88)
        self._update_path()

    def set_end_pos(self, pos):
        self.end_pos = pos
        self._update_path()

    def _update_path(self):
        path = QPainterPath()
        path.moveTo(self.start_pos)
        path.lineTo(self.end_pos)

        # 计算箭头角度和端点
        dx = self.end_pos.x() - self.start_pos.x()
        dy = self.end_pos.y() - self.start_pos.y()
        angle = math.atan2(dy, dx)
        
        # 只有当拖动了一定距离才绘制箭头，避免原点重合导致计算异常
        if math.hypot(dx, dy) > 5:
            arrow_size = 18
            arrow_p1 = QPointF(
                self.end_pos.x() - arrow_size * math.cos(angle - math.pi / 6),
                self.end_pos.y() - arrow_size * math.sin(angle - math.pi / 6)
            )
            arrow_p2 = QPointF(
                self.end_pos.x() - arrow_size * math.cos(angle + math.pi / 6),
                self.end_pos.y() - arrow_size * math.sin(angle + math.pi / 6)
            )
            path.moveTo(self.end_pos)
            path.lineTo(arrow_p1)
            path.moveTo(self.end_pos)
            path.lineTo(arrow_p2)

        pen = QPen(QColor(self.color), self.pen_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        pen.setCosmetic(True)
        self.setPen(pen)
        self.setPath(path)

    def shape(self):
        ps = QPainterPathStroker()
        ps.setWidth(15)
        return ps.createStroke(self.path())

    def contextMenuEvent(self, event):
        menu = QMenu()
        menu.setStyleSheet(MENU_STYLESHEET)
        del_action = menu.addAction("删除箭头")
        action = menu.exec(event.screenPos())
        menu.deleteLater()
        if action == del_action:
            if self.scene():
                view = self.scene().views()[0] if self.scene().views() else None
                self.scene().removeItem(self)
                if view and hasattr(view, 'deployment_changed'):
                    view.deployment_changed.emit()

# ============================================================
# 自定义组件：地图上的自定义多边形区域 (拖拽圈选)
# ============================================================
class AreaRectItem(QGraphicsObject):
    """自定义矩形区域 — 实线边框，支持拖拽边角缩放扩大"""
    def __init__(self, start_pos, color):
        super().__init__()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setAcceptHoverEvents(True)
        self.setZValue(87)  # 层级在线条和标记物下方

        self.start_pos = start_pos
        self.end_pos = start_pos
        self.base_color = QColor(color)
        self._rect = QRectF(start_pos, start_pos)
        self.is_creating = True       # 标识是否处于刚创建时的拖拽状态
        self.resize_mode = None       # 记录当前拖拽的边/角
        self._drag_start_pos = None
        self._drag_start_rect = None

    def set_end_pos(self, pos):
        self.end_pos = pos
        x = min(self.start_pos.x(), self.end_pos.x())
        y = min(self.start_pos.y(), self.end_pos.y())
        w = abs(self.start_pos.x() - self.end_pos.x())
        h = abs(self.start_pos.y() - self.end_pos.y())
        self.prepareGeometryChange()
        self._rect = QRectF(x, y, w, h)
        self.update()

    def finish_creation(self):
        self.is_creating = False

    def boundingRect(self):
        # 固定 margin，防止 cosmetic 实线边框在缩放时被裁剪产生残影
        # 点击宽容度 (_get_resize_mode) 可以继续动态使用 scale
        margin = 50
        return self._rect.adjusted(-margin, -margin, margin, margin)

    def shape(self):
        path = QPainterPath()
        path.addRect(self._rect)
        return path

    def paint(self, painter, option, widget=None):
        if self._rect.isEmpty():
            return
        # 实线边框，显示逻辑和区域边框线一样 — 无填充
        pen = QPen(self.base_color, 3, Qt.PenStyle.SolidLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        painter.drawRect(self._rect)

    def _get_resize_mode(self, pos):
        r = self._rect
        margin = 15
        if self.scene() and self.scene().views():
            scale = self.scene().views()[0].transform().m11()
            if scale > 0:
                margin = 15 / scale

        x, y = pos.x(), pos.y()
        left = abs(x - r.left()) < margin
        right = abs(x - r.right()) < margin
        top = abs(y - r.top()) < margin
        bottom = abs(y - r.bottom()) < margin

        # 角 (缩放)
        if left and top: return 'TL'
        if right and top: return 'TR'
        if left and bottom: return 'BL'
        if right and bottom: return 'BR'
        # 边 (单向扩大)
        if left: return 'L'
        if right: return 'R'
        if top: return 'T'
        if bottom: return 'B'
        # 内部 (移动整个框)
        if r.contains(pos): return 'MOVE'
        return None

    def hoverMoveEvent(self, event):
        if self.is_creating:
            super().hoverMoveEvent(event)
            return
        mode = self._get_resize_mode(event.position().toPoint())
        if mode in ('TL', 'BR'):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif mode in ('TR', 'BL'):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif mode in ('L', 'R'):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif mode in ('T', 'B'):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif mode == 'MOVE':
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event):
        self.setCursor(Qt.CursorShape.ArrowCursor)
        super().hoverLeaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.is_creating:
            mode = self._get_resize_mode(event.position().toPoint())
            if mode:
                self.resize_mode = mode
                self._drag_start_pos = event.position().toPoint()
                self._drag_start_rect = QRectF(self._rect)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.resize_mode and not self.is_creating:
            dp = event.position().toPoint() - self._drag_start_pos
            r = QRectF(self._drag_start_rect)

            if 'L' in self.resize_mode: r.setLeft(min(r.left() + dp.x(), r.right() - 5))
            if 'R' in self.resize_mode: r.setRight(max(r.right() + dp.x(), r.left() + 5))
            if 'T' in self.resize_mode: r.setTop(min(r.top() + dp.y(), r.bottom() - 5))
            if 'B' in self.resize_mode: r.setBottom(max(r.bottom() + dp.y(), r.top() + 5))
            if self.resize_mode == 'MOVE':
                r.translate(dp.x(), dp.y())

            self.prepareGeometryChange()
            self._rect = r
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.resize_mode and event.button() == Qt.MouseButton.LeftButton:
            self.resize_mode = None
            if self.scene():
                view = self.scene().views()[0] if self.scene().views() else None
                if view and hasattr(view, 'deployment_changed'):
                    view.deployment_changed.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu()
        menu.setStyleSheet(MENU_STYLESHEET)
        del_action = menu.addAction("删除区域")
        action = menu.exec(event.screenPos())
        menu.deleteLater()
        if action == del_action:
            if self.scene():
                view = self.scene().views()[0] if self.scene().views() else None
                self.scene().removeItem(self)
                if view and hasattr(view, 'deployment_changed'):
                    view.deployment_changed.emit()


# ============================================================
# JS 解析
# ============================================================
def js_to_json(text):
    text = re.sub(r'//[^\n]*', '', text)
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.DOTALL)
    text = re.sub(r'\n[ \t]*href\s*:\s*[^\n,]*\n', '\n', text)
    text = re.sub(r'\n[ \t]*href\s*:\s*[^\n,]*,\n', '\n', text)
    text = re.sub(r'\n[ \t]*href\s*:\s*[^\n]*$', '', text)
    text = re.sub(r',\s*\n\s*([}\]])', r'\n\1', text)
    text = re.sub(r'(?<=\{|\s|,|\n|\[)([a-zA-Z_]\w*)\s*:', r'"\1":', text)
    text = text.replace('undefined', 'null')
    text = re.sub(r',\s*([}\]])', r'\1', text)
    result = []
    in_str = False
    for c in text:
        if in_str:
            if c == '\\': result.append(c); continue
            if c in ('"', "'"): in_str = False
            result.append(c)
        else:
            if c in ('"', "'"): in_str = True; result.append('"')
            else: result.append(c)
    return ''.join(result)

def extract_js_object(content, var_path):
    parts = var_path.split('.')
    key = parts[0]
    # 正则需要同时兼容 window["key"] 和 window['key'] 两种引用写法
    pattern = rf'window\[[\'"]{re.escape(key)}[\'"]\]\s*=\s*' if len(parts)==1 else \
              rf'window\[[\'"]{re.escape(key)}[\'"]\]\.{re.escape(parts[1])}\s*=\s*'
    m = re.search(pattern, content)
    if not m: return None
    start = m.end()
    depth = 0; in_str = False; skip_next = False
    for i in range(start, len(content)):
        # 修正转义字符跳过方式：不能用 i+=1 (循环变量会被覆盖), 用 skip_next 标记
        if skip_next:
            skip_next = False
            continue
        c = content[i]
        if in_str:
            if c == '\\': skip_next = True; continue
            if c in ('"',"'"): in_str = False
            continue
        if c in ('"',"'"): in_str = True
        elif c in ('{','['): depth += 1
        elif c in ('}',']'):
            depth -= 1
            if depth == 0:
                try: return json.loads(js_to_json(content[start:i+1]))
                except: return None
    return None

def parse_map_config(config_path):
    with open(config_path, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    code = config_path.stem.replace('map_','')
    info = extract_js_object(content, f'{code}.info')
    if not info: return None

    # 兼容旧版字段
    pc_init = extract_js_object(content, f'{code}_pc.init') or []
    pc_article = extract_js_object(content, f'{code}_pc.mapArticle') or []
    nav_r = extract_js_object(content, f'{code}_pc.navRegion')
    nav_ri = extract_js_object(content, f'{code}_pc.navRegionInfo')

    # 兼容新版字段 (navList, init_g/init_s/deploy)
    if not nav_r: nav_r = extract_js_object(content, f'{code}_pc.navList') or []
    if not nav_ri: nav_ri = extract_js_object(content, f'{code}_pc.navListInfo') or []
    pc_init_g = extract_js_object(content, f'{code}_pc.init_g') or []
    pc_init_s = extract_js_object(content, f'{code}_pc.init_s') or []
    pc_deploy = extract_js_object(content, f'{code}_pc.deploy') or []

    return {
        'code':code,'name':None,'info':info,
        'pc_data':pc_init,'pc_article':pc_article,
        'pc_init_g':pc_init_g,'pc_init_s':pc_init_s,'pc_deploy':pc_deploy,
        'nav_region':nav_r,'nav_region_info':nav_ri,
        'map_border':info.get('border',[]),
        'map_border2':info.get('border2',[]),
        'sector':info.get('sector',3),'rotate':info.get('rotate',False),
        'width':info.get('width',100000),'height':info.get('height',100000),
        'centerX':info.get('centerX',0),'centerY':info.get('centerY',0),
    }

def parse_border_point(s):
    try:
        parts = s.split(',')
        return (float(parts[0].split('=')[1]),
                float(parts[1].split('=')[1]),
                float(parts[2].split('=')[1]))
    except: return None

def convert_points(data, sector_idx=0):
    points = []
    seen_sigs = set()

    def add_items(items):
        for item in items:
            # 没有坐标属性的数据只用作侧边栏展示，不能画在地图上
            if 'x' not in item or 'y' not in item:
                continue
            try:
                wx = float(item['x'])
                wy = float(item['y'])
            except:
                continue

            name = item.get('name', '')
            name = name.replace('密集阵', '火神炮')
            icon = item.get('icon', '')

            sig = (name, icon, wx, wy)
            if sig in seen_sigs:
                continue
            seen_sigs.add(sig)

            border_pts = []
            for bp in item.get('border', []):
                parsed = parse_border_point(bp)
                if parsed:
                    border_pts.append((parsed[0], parsed[1]))

            points.append({
                'name': name, 'icon': icon,
                'wx': wx, 'wy': wy,
                'isRegion': str(item.get('isRegion', 'false')).lower() == 'true',
                'border': border_pts,
                'camp': item.get('阵营', ''),
            })

    # 旧版数据结构
    init_data = data.get('pc_data', [])
    article_data = data.get('pc_article', [])
    if init_data and sector_idx < len(init_data):
        add_items(init_data[sector_idx].get('typeList', []))
    if article_data and sector_idx < len(article_data):
        add_items(article_data[sector_idx])

    # 新版数据结构 (全局据点 + 区域据点 + 独立载具)
    add_items(data.get('pc_init_g', []))
    init_s = data.get('pc_init_s', [])
    if init_s and sector_idx < len(init_s):
        add_items(init_s[sector_idx].get('typeList', []))
    add_items(data.get('pc_deploy', []))

    return points


# ============================================================
# 动态分类系统 — 取代旧版硬编码 POINT_DATA
# ============================================================

# 关键词回退表：当物品名在 nav_region_info 中找不到时，按名称关键词推断分类
_CATEGORY_KEYWORDS = [
    ('据点',             ['据点']),
    ('基地部署点',         ['基地', '部署点']),
    ('载具',             ['突击车', '冲锋舟', '突击炮', '全地形车', '主战坦克',
                          '装甲车', '直升机', '坦克', '战斗机', '摩托艇',
                          '防空车', '步战车', '战术车', '运输车', '侦察直升机',
                          '越野车', '轻型坦克']),
    ('载具补给站',         ['载具补给站', '补给站']),
    ('固定弹药箱',         ['弹药箱', '弹药']),
    ('固定武器',          ['机枪', '防空炮', '岸防炮', '岸防', '火神炮']),
    ('装置',             ['滑索', '电梯', '缆车']),
]


def _guess_category(name):
    """关键词回退：当物品名不在当前地图 nav 分类中时，按名称推断所属分类"""
    for cat, keywords in _CATEGORY_KEYWORDS:
        for kw in keywords:
            if kw in name:
                return cat
    return '其他'


def _build_dynamic_categories(nav_sector):
    """
    从 nav_region_info 的当前 sector 数据构建：
      categories: [{name: '载具', items: [{name, num, icon}, ...]}, ...]
      name_to_cat: {物品名 → 分类名}
    """
    categories = []
    name_to_cat = {}

    for group in (nav_sector or []):
        title = group.get('title', '')
        # 跳过"全部"组 (它是所有物品的平铺，不是独立分类)
        if title == '全部':
            continue
        # 跳过"据点"组 (侧边栏不显示据点，只作为分类映射使用)
        if title == '据点':
            for item in group.get('typeList', []):
                name_to_cat[item['name']] = title
            continue

        items = []
        for item in group.get('typeList', []):
            name = item.get('name', '')
            name = name.replace('密集阵', '火神炮')
            num = item.get('num', 0)
            # 数量为 0 且当前组下只有这一项 → 跳过整个组
            items.append({
                'name': name,
                'num': num,
                'icon': item.get('icon', ''),
                'camp': item.get('阵营', ''),
            })
            name_to_cat[name] = title

        if items:
            categories.append({'name': title, 'items': items})

    # 兜底：针对「乌姆斯运河」等偷懒地图 — 官方把所有点位全塞在"全部"组里，
    # 其他分组为空，导致上方循环产出空的 categories。这里强制从"全部"提取并自动分类。
    if not categories and nav_sector:
        all_items = []
        for g in nav_sector:
            if g.get('title') == '全部':
                all_items = g.get('typeList', [])
                break

        cat_dict = {}
        for it in all_items:
            name = it.get('name', '')
            name = name.replace('密集阵', '火神炮')
            cat_name = _guess_category(name)
            name_to_cat[name] = cat_name
            if cat_name not in cat_dict:
                cat_dict[cat_name] = []
            cat_dict[cat_name].append({
                'name': name,
                'num': it.get('num', 0),
                'icon': it.get('icon', ''),
                'camp': it.get('阵营', ''),
            })

        # 按官方习惯排序输出
        order = ['据点', '基地部署点', '载具', '载具补给站', '固定弹药箱', '固定武器', '装置', '其他']
        for o in order:
            if o in cat_dict and o != '据点':
                categories.append({'name': o, 'items': cat_dict[o]})
        for cat_name, items in cat_dict.items():
            if cat_name not in order and cat_name != '据点':
                categories.append({'name': cat_name, 'items': items})

    return categories, name_to_cat


# ============================================================
# 数据加载
# ============================================================
_map_cache = {}
_available_maps = []
_icon_pixmaps = {}

def load_all_maps():
    global _map_cache, _available_maps
    _map_cache = {}; _available_maps = []
    for code, name, folder in MAP_LIST:
        p = CONFIG_DIR / f'map_{code}.js'
        if not p.exists(): continue
        data = parse_map_config(p)
        if not data: continue
        data['name'] = name; data['folder'] = folder
        _map_cache[code] = data
        img_path = MAPS_DIR / f"{name}_攻防模式.png"
        if not img_path.exists(): img_path = MAPS_DIR / f"{name}.png"
        if img_path.exists():
            _available_maps.append({'code':code,'name':name,'sector':data['sector'],
                                    'rotate':data['rotate'],'folder':folder})


def load_icons():
    """加载图标；存储时同时记录去除前缀的短键，方便跨地图匹配"""
    global _icon_pixmaps
    _icon_pixmaps = {}
    if not ICONS_DIR.exists(): return
    from PIL import Image
    for f in ICONS_DIR.rglob("*.png"):
        try:
            img = Image.open(f).convert("RGBA")
            data = img.tobytes("raw", "RGBA")
            qimg = QImage(data, img.width, img.height, QImage.Format.Format_RGBA8888)
            if not qimg.isNull():
                pm = QPixmap.fromImage(qimg)
                stem = f.stem
                _icon_pixmaps[stem] = pm
                # 同时储存去掉 nav_/deploy_/q_ 前缀后的短键
                for prefix in ('nav_', 'deploy_', 'q_'):
                    if stem.startswith(prefix):
                        short = stem[len(prefix):]
                        if short not in _icon_pixmaps:
                            _icon_pixmaps[short] = pm
                        break
        except: pass


def _find_icon(icon_key):
    """
    查找图标 pixmap：先精确匹配，再尝试去掉常见前缀 (nav_/deploy_/q_)
    """
    if not icon_key:
        return None
    if icon_key in _icon_pixmaps:
        return _icon_pixmaps[icon_key]
    for prefix in ('nav_', 'deploy_', 'q_'):
        if icon_key.startswith(prefix):
            short = icon_key[len(prefix):]
            if short in _icon_pixmaps:
                return _icon_pixmaps[short]
    return None


def get_dynamic_icon(name, camp, icon_key, view):
    """根据当前视角和阵营，动态替换基地部署点图标"""
    is_attacker = ('进攻' in name) or ('进攻' in camp)
    is_defender = ('防守' in name) or ('防守' in camp)

    # 核心：拦截基地部署点，进行动态图标替换
    if '基地' in name or 'jdbsd' in icon_key:
        if is_attacker:
            dynamic_key = 'g_jdbsd_g' if view == 'attack' else 'g_jdbsd_r'
        elif is_defender:
            dynamic_key = 'f_jdbsd_g' if view == 'defend' else 'f_jdbsd_r'
        else:
            dynamic_key = icon_key

        pix = _icon_pixmaps.get(dynamic_key)
        if pix and not pix.isNull():
            return pix

    # 非基地或动态图标缺失，走常规去前缀提取
    return _find_icon(icon_key)


# ============================================================
# 侧边栏 — 完全由当前地图动态分类驱动
# ============================================================
# ============================================================
# 左侧部署侧边栏
# ============================================================
# ============================================================
# ============================================================
# 左侧部署侧边栏 (集成小队、载具、工事，支持全局滚动)
# ============================================================
class DeploySidebar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(290)
        self.setStyleSheet(f"background:{C['bg2']}; border-right:1px solid {C['border']};")
        self.squad_count = 0

        # 整体采用一个大滚动区域，防止后续载具和工事加多后界面溢出
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("""
            QScrollArea { border: none; background: transparent; }
            QScrollBar:vertical { border: none; background: transparent; width: 6px; margin: 0px; }
            QScrollBar::handle:vertical { background: #2f3233; min-height: 30px; border-radius: 3px; }
            QScrollBar::handle:vertical:hover { background: #586669; }
            QScrollBar::handle:vertical:pressed { background: #9a9b9b; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                border: none; background: none; height: 0px;
            }
        """)

        # 滚动区域内的核心承载容器
        self.content_widget = QWidget()
        self.content_widget.setStyleSheet("background:transparent;")
        layout = QVBoxLayout(self.content_widget)
        layout.setContentsMargins(15, 20, 15, 20)
        layout.setSpacing(12)

        # ==========================================
        # 0. 顶部大标题
        # ==========================================
        title_text = "部 署 (点击图标激活)" if IS_ANDROID else "部 署"
        self.lbl_main_title = QLabel(title_text)
        self.lbl_main_title.setStyleSheet(
            f"color:{C['text_bright']}; font-size:22px; font-weight:bold; background:transparent;"
        )
        layout.addWidget(self.lbl_main_title)

        # 标题下方水平分割线
        line_main = QFrame()
        line_main.setFrameShape(QFrame.Shape.HLine)
        line_main.setStyleSheet(f"color:{C['border']}; border:none; background:{C['border']};")
        line_main.setFixedHeight(1)
        layout.addWidget(line_main)

        # ==========================================
        # 0.5 基础工具栏 (无缝分段组合键)
        # ==========================================
        tools_layout = QHBoxLayout()
        tools_layout.setContentsMargins(0, 0, 0, 0)
        tools_layout.setSpacing(12)

        self.btn_undo = QPushButton("撤销")
        self.btn_redo = QPushButton("恢复")
        self.btn_save = QPushButton("保存")
        self.btn_load = QPushButton("读取")

        # 撤销/恢复 组合样式
        self.btn_undo.setStyleSheet(f"QPushButton {{ background-color: {C['bg3']}; color: {C['text_bright']}; border: 1px solid {C['border']}; border-right: none; border-top-left-radius: 4px; border-bottom-left-radius: 4px; font-size: 13px; font-weight: bold; }} QPushButton:hover {{ border: 1px solid {C['gold']}; color: {C['gold']}; }} QPushButton:disabled {{ color: {C['text_dim']}; border: 1px solid {C['border']}; border-right:none; }}")
        self.btn_redo.setStyleSheet(f"QPushButton {{ background-color: {C['bg3']}; color: {C['text_bright']}; border: 1px solid {C['border']}; border-top-right-radius: 4px; border-bottom-right-radius: 4px; font-size: 13px; font-weight: bold; }} QPushButton:hover {{ border: 1px solid {C['gold']}; color: {C['gold']}; }} QPushButton:disabled {{ color: {C['text_dim']}; border: 1px solid {C['border']}; }}")

        # 保存/读取 组合样式
        self.btn_save.setStyleSheet(f"QPushButton {{ background-color: {C['bg3']}; color: {C['text_bright']}; border: 1px solid {C['border']}; border-right: none; border-top-left-radius: 4px; border-bottom-left-radius: 4px; font-size: 13px; font-weight: bold; }} QPushButton:hover {{ border: 1px solid {C['green']}; color: {C['green']}; }}")
        self.btn_load.setStyleSheet(f"QPushButton {{ background-color: {C['bg3']}; color: {C['text_bright']}; border: 1px solid {C['border']}; border-top-right-radius: 4px; border-bottom-right-radius: 4px; font-size: 13px; font-weight: bold; }} QPushButton:hover {{ border: 1px solid {C['green']}; color: {C['green']}; }}")

        for btn in (self.btn_undo, self.btn_redo, self.btn_save, self.btn_load):
            btn.setFixedHeight(28)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

        group1 = QHBoxLayout()
        group1.setSpacing(0)
        group1.addWidget(self.btn_undo)
        group1.addWidget(self.btn_redo)

        group2 = QHBoxLayout()
        group2.setSpacing(0)
        group2.addWidget(self.btn_save)
        group2.addWidget(self.btn_load)

        tools_layout.addLayout(group1)
        tools_layout.addLayout(group2)

        self.btn_undo.clicked.connect(self._on_undo_clicked)
        self.btn_redo.clicked.connect(self._on_redo_clicked)
        self.btn_undo.setEnabled(False)
        self.btn_redo.setEnabled(False)
        self.btn_save.clicked.connect(self._on_save_clicked)
        self.btn_load.clicked.connect(self._on_load_clicked)

        layout.addLayout(tools_layout)
        layout.addSpacing(12)

        # ==========================================
        # 1. 部署小队
        # ==========================================
        self.lbl_title_squad = QLabel("部署小队")
        self.lbl_title_squad.setStyleSheet(
            f"color:{C['text_bright']}; font-size:16px; font-weight:bold; background:transparent;"
        )
        layout.addWidget(self.lbl_title_squad)

        line1 = QFrame()
        line1.setFrameShape(QFrame.Shape.HLine)
        line1.setStyleSheet(f"color:{C['border']}; border:none; background:{C['border']};")
        line1.setFixedHeight(1)
        layout.addWidget(line1)

        # 小队图标容器 (FlowLayout 自动折行)
        self.list_widget = QWidget()
        self.list_widget.setStyleSheet("background:transparent; border:none;")
        self.flow_layout = FlowLayout(self.list_widget, margin=0, spacing=12)
        layout.addWidget(self.list_widget)

        # 加号按钮
        self.btn_add_squad = QPushButton("+")
        self.btn_add_squad.setFixedSize(40, 40)  # ~1.33x origin
        self.btn_add_squad.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_squad.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['bg3']};
                color: {C['text_bright']};
                border: 2px dashed {C['border']};
                border-radius: 20px;
                font-size: 24px;
                font-weight: bold;
                padding-bottom: 2px;
            }}
            QPushButton:hover {{
                background-color: {C['hover']};
                border: 2px dashed #586669;
            }}
        """)
        self.btn_add_squad.clicked.connect(self._add_next_squad)

        # 初始化预设的 5 个小队
        for letter, name, color in INITIAL_SQUADS:
            self._add_squad_icon(letter, color)
        self.flow_layout.addWidget(self.btn_add_squad)

        layout.addSpacing(16)

        # ==========================================
        # 2. 部署载具
        # ==========================================
        self.lbl_title_vehicle = QLabel("部署载具")
        self.lbl_title_vehicle.setStyleSheet(
            f"color:{C['text_bright']}; font-size:16px; font-weight:bold; background:transparent;"
        )
        layout.addWidget(self.lbl_title_vehicle)

        line2 = QFrame()
        line2.setFrameShape(QFrame.Shape.HLine)
        line2.setStyleSheet(f"color:{C['border']}; border:none; background:{C['border']};")
        line2.setFixedHeight(1)
        layout.addWidget(line2)

        # 载具容器 (FlowLayout 自动折行)
        self.vehicle_widget = QWidget()
        self.vehicle_widget.setStyleSheet("background:transparent;")
        self.vehicle_layout = FlowLayout(self.vehicle_widget, margin=0, spacing=10)
        layout.addWidget(self.vehicle_widget)

        # 自动扫描并加载载具图标
        self._load_vehicle_icons()

        layout.addSpacing(16)

        # ==========================================
        # 3. 部署工事
        # ==========================================
        self.lbl_title_fort = QLabel("部署工事")
        self.lbl_title_fort.setStyleSheet(
            f"color:{C['text_bright']}; font-size:16px; font-weight:bold; background:transparent;"
        )
        layout.addWidget(self.lbl_title_fort)

        line3 = QFrame()
        line3.setFrameShape(QFrame.Shape.HLine)
        line3.setStyleSheet(f"color:{C['border']}; border:none; background:{C['border']};")
        line3.setFixedHeight(1)
        layout.addWidget(line3)

        # 工事容器
        self.fort_widget = QWidget()
        self.fort_widget.setStyleSheet("background:transparent;")
        self.fort_layout = FlowLayout(self.fort_widget, margin=0, spacing=12)
        layout.addWidget(self.fort_widget)

        # 加载工事图标
        self._load_fort_icons()

        # ==========================================
        # 4. 自由绘制及图形工具
        # ==========================================
        self.lbl_title_draw = QLabel("自由绘制")
        self.lbl_title_draw.setStyleSheet(
            f"color:{C['text_bright']}; font-size:16px; font-weight:bold; background:transparent;"
        )
        layout.addWidget(self.lbl_title_draw)

        line4 = QFrame()
        line4.setFrameShape(QFrame.Shape.HLine)
        line4.setStyleSheet(f"color:{C['border']}; border:none; background:{C['border']};")
        line4.setFixedHeight(1)
        layout.addWidget(line4)

        self.draw_widget = QWidget()
        self.draw_widget.setStyleSheet("background:transparent;")
        self.draw_layout = QHBoxLayout(self.draw_widget)
        self.draw_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.draw_widget)

        pen_text = "👆 触控画笔" if IS_ANDROID else "启用画笔"
        self.btn_freehand = QPushButton(pen_text)
        self.btn_freehand.setFixedSize(115, 36)
        self.btn_freehand.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_freehand.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['bg3']};
                color: {C['text_bright']};
                border: 1px solid {C['border']};
                border-radius: 6px;
                font-size: 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{ border: 1px solid {C['gold']}; color: {C['gold']}; }}
        """)
        self.btn_freehand.clicked.connect(self._toggle_pen)
        self.draw_layout.addWidget(self.btn_freehand)

        self.btn_graphics = QPushButton("图形工具 ▾")
        self.btn_graphics.setFixedSize(115, 36)
        self.btn_graphics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_graphics.setStyleSheet(self.btn_freehand.styleSheet())
        self.btn_graphics.clicked.connect(self._toggle_graphics_panel)
        self.draw_layout.addWidget(self.btn_graphics)
        self.draw_layout.addStretch()

        # 图形工具展开面板 (默认隐藏)
        self.graphics_panel = QWidget()
        self.graphics_panel.setStyleSheet("background:transparent;")
        gp_layout = QVBoxLayout(self.graphics_panel)
        gp_layout.setContentsMargins(0, 8, 0, 0)
        gp_layout.setSpacing(10)
        self.graphics_panel.hide()

        self.current_gfx_tool = 'arrow'
        self.current_gfx_color = C['red']

        # 图形选择：箭头 / 区域
        tool_layout = QHBoxLayout()
        tool_layout.setContentsMargins(0,0,0,0)
        self.btn_tool_arrow = QPushButton("绘制箭头")
        self.btn_tool_area = QPushButton("绘制矩形")
        for btn in (self.btn_tool_arrow, self.btn_tool_area):
            btn.setFixedHeight(30)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tool_arrow.clicked.connect(lambda: self._set_gfx_tool('arrow'))
        self.btn_tool_area.clicked.connect(lambda: self._set_gfx_tool('area'))
        tool_layout.addWidget(self.btn_tool_arrow)
        tool_layout.addWidget(self.btn_tool_area)
        gp_layout.addLayout(tool_layout)

        # 颜色选择
        color_container = QWidget()
        self.gfx_color_layout = FlowLayout(color_container, margin=0, spacing=8)
        self.gfx_color_btns = []
        gfx_colors = [
            ("红色", C['red']), ("绿色", C['green']), ("黄色", C['gold']),
            ("蓝色", "#3366FF"), ("紫色", "#9C27B0"), ("白色", C['white'])
        ]
        for name, hx in gfx_colors:
            btn = QPushButton()
            btn.setFixedSize(24, 24)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(name)
            btn.color_hex = hx
            btn.clicked.connect(lambda checked, c=hx: self._set_gfx_color(c))
            self.gfx_color_layout.addWidget(btn)
            self.gfx_color_btns.append(btn)
        gp_layout.addWidget(color_container)

        layout.addWidget(self.graphics_panel)
        self._update_gfx_ui()

        # 底部弹簧，将所有模块往上顶
        layout.addStretch()

        # 最后将装配好的完整列表放进滚动区域
        scroll.setWidget(self.content_widget)
        main_layout.addWidget(scroll)

        # ==========================================
        # 5. 底部：关于部署工具
        # ==========================================
        self.btn_about = QPushButton("关于部署工具")
        self.btn_about.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about.setStyleSheet(f"""
            QPushButton {{
                color: {C['white']};
                background: transparent;
                border: none;
                font-size: 18px;
                font-weight: bold;
                text-decoration: none;
            }}
            QPushButton:hover {{
                color: {C['gold']};
            }}
        """)
        self.btn_about.clicked.connect(self._show_about_dialog)
        main_layout.addWidget(self.btn_about, alignment=Qt.AlignmentFlag.AlignHCenter)
        main_layout.addSpacing(10)

    def _show_about_dialog(self):
        """弹出关于窗口并处理超链接跳转"""
        dialog = QDialog(self)
        dialog.setWindowTitle("关于")
        dialog_height = 210 if IS_ANDROID else 160
        dialog.setFixedSize(280, dialog_height)
        
        # 保持与主程序一致的暗黑UI风格，超链接设为浅蓝色并防止点击后变紫
        dialog.setStyleSheet(f"""
            QDialog {{
                background-color: {C['bg3']};
                border: 1px solid {C['border']};
            }}
            QLabel {{
                color: {C['white']};
                font-size: 14px;
                font-weight: bold;
                background: transparent;
            }}
            /* 强制未访问和已访问的链接都显示为目标颜色，解决变紫的问题 */
            a, a:link, a:visited {{
                color: #66ccff;
                text-decoration: none;
            }}
            a:hover {{
                color: {C['gold']};
                text-decoration: none;
            }}
        """)

        vbox = QVBoxLayout(dialog)
        vbox.setSpacing(10)
        vbox.setContentsMargins(25, 25, 25, 25)

        # 1. 版本
        lbl_version = QLabel("版本: 1.1")

        # 2. 作者 (开启外部链接跳转，双重强制颜色且无下划线)
        lbl_author = QLabel('作者: <a href="https://space.bilibili.com/189854873" style="color:#66ccff; text-decoration:none;"><font color="#66ccff">MAX_HYY</font></a>')
        lbl_author.setOpenExternalLinks(True)

        # 3. 更新 (开启外部链接跳转，双重强制颜色且无下划线)
        lbl_update = QLabel('<a href="https://pan.quark.cn/s/cc701ae8eb19" style="color:#66ccff; text-decoration:none;"><font color="#66ccff">更新最新版</font></a>')
        lbl_update.setOpenExternalLinks(True)

        vbox.addWidget(lbl_version)
        vbox.addWidget(lbl_author)
        vbox.addWidget(lbl_update)

        # 移动端触控操作提示
        if IS_ANDROID:
            lbl_tips = QLabel("📱 长按地图唤出菜单\n👆 双指捏合缩放")
            lbl_tips.setStyleSheet(f"color: {C['green']}; font-size: 12px; font-weight: normal;")
            vbox.addWidget(lbl_tips)

        vbox.addStretch()

        dialog.exec()

    def _on_undo_clicked(self):
        main_window = self.window()
        if hasattr(main_window, 'map_view'):
            main_window.map_view.undo()

    def _on_redo_clicked(self):
        main_window = self.window()
        if hasattr(main_window, 'map_view'):
            main_window.map_view.redo()

    def set_undo_redo_state(self, can_undo, can_redo):
        self.btn_undo.setEnabled(can_undo)
        self.btn_redo.setEnabled(can_redo)

    def _on_save_clicked(self):
        main_window = self.window()
        if hasattr(main_window, 'save_deployment'):
            main_window.save_deployment()

    def _on_load_clicked(self):
        main_window = self.window()
        if hasattr(main_window, 'load_deployment'):
            main_window.load_deployment()

    def _add_squad_icon(self, letter, color):
        icon = DraggableSquadIcon(letter, color, self.list_widget)
        self.flow_layout.addWidget(icon)
        self.squad_count += 1

    def _add_next_squad(self):
        # 按 A-Z 生成，超出 Z 后停止（即最多 26 支小队）
        if self.squad_count >= 26:
            return

        letter = chr(65 + self.squad_count)  # 65 是 'A'

        if self.squad_count < len(INITIAL_SQUADS):
            color = INITIAL_SQUADS[self.squad_count][2]
        else:
            # 取拓展颜色池，超出 10 个颜色就循环复用
            color_index = (self.squad_count - len(INITIAL_SQUADS)) % len(EXTRA_COLORS)
            color = EXTRA_COLORS[color_index]

        # 移除加号 -> 添加新小队图标 -> 再把加号放在最后面
        self.flow_layout.removeWidget(self.btn_add_squad)
        self._add_squad_icon(letter, color)

        if self.squad_count < 26:
            self.flow_layout.addWidget(self.btn_add_squad)
        else:
            self.btn_add_squad.hide()  # 达到上限则隐藏加号

    def _load_vehicle_icons(self):
        """从 df_maps/icons/zj/ 目录自动加载所有载具图标"""
        zj_dir = ICONS_DIR / "zj"
        if not zj_dir.exists():
            return

        loaded_keys = set()

        for f in sorted(zj_dir.glob("*.png")):
            stem = f.stem

            # 1. 提取核心键名：去前缀 (nav_/deploy_/q_)，再取第一个 token
            core_key = re.sub(r'^(deploy_|nav_|q_)', '', stem).lower()
            core_key = re.split(r'[_=\-]', core_key)[0]

            # 去重：防止同一种载具出现两个图标（如 aakfc.png 和 deploy_aakfc.png）
            if core_key in loaded_keys:
                continue
            loaded_keys.add(core_key)

            # 2. 优先从文件名提取中文，兜底走映射表
            zh_match = re.search(r'[\u4e00-\u9fa5]+', stem)
            if zh_match:
                zh_name = zh_match.group()
            else:
                zh_name = _VEHICLE_NAME_MAP.get(core_key, core_key)

            pixmap = QPixmap(str(f))
            if pixmap.isNull():
                continue

            icon = DeployVehicleIcon(core_key, pixmap, zh_name, self.vehicle_widget)
            self.vehicle_layout.addWidget(icon)

    def _load_fort_icons(self):
        """加载预设工事图标到侧边栏"""
        forts = [
            ("q_gdjq",  "碉堡"),
            ("q_gdaap", "AA炮"),
            ("q_afp",   "岸防炮"),
            ("q_mjz",   "火神炮"),
        ]
        for key, zh_name in forts:
            pix = _find_icon(key)
            if pix and not pix.isNull():
                icon_widget = DeployFortIcon(key, pix, zh_name, self.fort_widget)
                self.fort_layout.addWidget(icon_widget)

    def _toggle_pen(self, checked):
        """切换画笔启用/停用状态"""
        main_window = self.window()
        if not hasattr(main_window, 'map_view'):
            return

        current_brush = main_window.map_view.selected_brush_data
        if current_brush and current_brush[0] == 'freehand':
            main_window.map_view.set_brush(None)
        else:
            main_window.pen_settings_widget.show()
            main_window.pen_settings_widget._apply_brush()
            main_window.update_overlay_positions()

    def set_pen_active_style(self, is_active):
        """控制画笔按钮在 激活/闲置 状态下的样式表现"""
        if is_active:
            self.btn_freehand.setText("停用画笔")
            self.btn_freehand.setStyleSheet(f"""
                QPushButton {{
                    background-color: {C['gold']};
                    color: {C['bg']};
                    border: 1px solid {C['gold']};
                    border-radius: 6px;
                    font-size: 14px;
                    font-weight: bold;
                }}
            """)
            # 互斥处理：如果开启了画笔，则关闭图形工具面板
            if hasattr(self, 'graphics_panel') and not self.graphics_panel.isHidden():
                self._toggle_graphics_panel()
        else:
            inactive_text = "👆 触控画笔" if IS_ANDROID else "启用画笔"
            self.btn_freehand.setText(inactive_text)
            self.btn_freehand.setStyleSheet(f"""
                QPushButton {{
                    background-color: {C['bg3']};
                    color: {C['text_bright']};
                    border: 1px solid {C['border']};
                    border-radius: 6px;
                    font-size: 14px;
                    font-weight: bold;
                }}
                QPushButton:hover {{
                    border: 1px solid {C['gold']};
                    color: {C['gold']};
                }}
            """)

    # ------------------ 图形工具控制方法 ------------------

    def _toggle_graphics_panel(self):
        if self.graphics_panel.isHidden():
            self.graphics_panel.show()
            self.btn_graphics.setText("图形工具 ▴")
            self.btn_graphics.setStyleSheet(f"""
                QPushButton {{ background-color: {C['bg3']}; color: {C['gold']}; border: 1px solid {C['gold']}; border-radius: 6px; font-size: 14px; font-weight: bold; }}
            """)
            self._apply_gfx_brush()
            # 互斥处理：如果画笔在使用中，则关闭画笔
            main_window = self.window()
            if main_window and hasattr(main_window, 'pen_settings_widget') and not main_window.pen_settings_widget.isHidden():
                main_window.pen_settings_widget._deactivate()
        else:
            self.graphics_panel.hide()
            self.btn_graphics.setText("图形工具 ▾")
            self.btn_graphics.setStyleSheet(f"""
                QPushButton {{ background-color: {C['bg3']}; color: {C['text_bright']}; border: 1px solid {C['border']}; border-radius: 6px; font-size: 14px; font-weight: bold; }}
                QPushButton:hover {{ border: 1px solid {C['gold']}; color: {C['gold']}; }}
            """)
            main_window = self.window()
            if hasattr(main_window, 'map_view'):
                main_window.map_view.set_brush(None)

    def _set_gfx_tool(self, tool_type):
        self.current_gfx_tool = tool_type
        self._update_gfx_ui()
        self._apply_gfx_brush()

    def _set_gfx_color(self, c):
        self.current_gfx_color = c
        self._update_gfx_ui()
        self._apply_gfx_brush()

    def _update_gfx_ui(self):
        act_style = f"background-color: {C['hover']}; color: {C['white']}; border: 1px solid {C['text_dim']}; border-radius: 4px; font-weight:bold;"
        inact_style = f"background-color: transparent; color: {C['text_dim']}; border: 1px solid {C['border']}; border-radius: 4px;"
        self.btn_tool_arrow.setStyleSheet(act_style if self.current_gfx_tool == 'arrow' else inact_style)
        self.btn_tool_area.setStyleSheet(act_style if self.current_gfx_tool == 'area' else inact_style)

        for btn in self.gfx_color_btns:
            if btn.color_hex == self.current_gfx_color:
                btn.setStyleSheet(f"background-color: {btn.color_hex}; border: 2px solid {C['white']}; border-radius: 12px;")
            else:
                btn.setStyleSheet(f"background-color: {btn.color_hex}; border: 2px solid transparent; border-radius: 12px;")

    def _apply_gfx_brush(self):
        main_window = self.window()
        if hasattr(main_window, 'map_view'):
            main_window.map_view.set_brush((self.current_gfx_tool, self.current_gfx_color))


# ============================================================
# 自动折叠换行布局 (FlowLayout)
# ============================================================
class FlowLayout(QLayout):
    def __init__(self, parent=None, margin=0, spacing=6):
        super().__init__(parent)
        self.itemList = []
        self.setContentsMargins(margin, margin, margin, margin)
        self.setSpacing(spacing)

    def __del__(self):
        item = self.takeAt(0)
        while item:
            item = self.takeAt(0)

    def addItem(self, item):
        self.itemList.append(item)

    def count(self):
        return len(self.itemList)

    def itemAt(self, index):
        if 0 <= index < len(self.itemList):
            return self.itemList[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self.itemList):
            return self.itemList.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._doLayout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._doLayout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self.itemList:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _doLayout(self, rect, testOnly):
        x, y, lineHeight = rect.x(), rect.y(), 0
        spacing = self.spacing()
        for item in self.itemList:
            spaceX = spacing
            spaceY = spacing
            nextX = x + item.sizeHint().width() + spaceX
            if nextX - spaceX > rect.right() and lineHeight > 0:
                x = rect.x()
                y = y + lineHeight + spaceY
                nextX = x + item.sizeHint().width() + spaceX
                lineHeight = 0
            if not testOnly:
                item.setGeometry(QRect(QPoint(x, y), item.sizeHint()))
            x = nextX
            lineHeight = max(lineHeight, item.sizeHint().height())
        return y + lineHeight - rect.y()


class Sidebar(QFrame):
    map_selected = Signal(str)
    sector_changed = Signal(int)
    view_changed = Signal(str)
    filter_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(290)
        self.setStyleSheet(f"background:{C['bg2']}; border-left:1px solid {C['border']};")
        self._nav_counts = {}
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 20, 15, 15)
        layout.setSpacing(14)

        # 1. 切换地图区域 (胶囊按钮式)
        map_widget = QWidget()
        map_layout = QHBoxLayout(map_widget)
        map_layout.setContentsMargins(0, 0, 0, 0)

        self.lbl_map = QLabel("攀升 <span style='color:#586669; font-size:12px; font-weight:normal;'>( PC | 攻防模式 )</span>")
        self.lbl_map.setStyleSheet(f"color:{C['text_bright']}; font-size:18px; font-weight:bold; background:transparent;")

        self.btn_map_switch = QPushButton("切换地图 ▾")
        self.btn_map_switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_map_switch.setFixedSize(86, 26)
        self.btn_map_switch.setStyleSheet(f"""
            QPushButton {{
                color: {C['text_bright']};
                background-color: {C['bg3']};
                border: 1px solid {C['border']};
                border-radius: 13px;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: {C['hover']};
                border: 1px solid #586669;
            }}
        """)
        self.btn_map_switch.clicked.connect(self._show_map_menu)

        map_layout.addWidget(self.lbl_map)
        map_layout.addStretch()
        map_layout.addWidget(self.btn_map_switch)
        layout.addWidget(map_widget)

        # 分割线
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"color:{C['border']};")
        layout.addWidget(line)

        # 2. 进攻\防守视角 (btn-view-change)
        view_widget = QWidget()
        view_widget.setStyleSheet(f"background:{C['bg3']}; border-radius:4px; border:1px solid {C['border']};")
        view_layout = QHBoxLayout(view_widget)
        view_layout.setContentsMargins(3, 3, 3, 3)
        view_layout.setSpacing(2)

        self.btn_atk = QPushButton("攻方视角")
        self.btn_def = QPushButton("守方视角")
        for btn in (self.btn_atk, self.btn_def):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(34)

        self.btn_atk.clicked.connect(lambda: self.view_changed.emit('attack'))
        self.btn_def.clicked.connect(lambda: self.view_changed.emit('defend'))
        view_layout.addWidget(self.btn_atk)
        view_layout.addWidget(self.btn_def)
        layout.addWidget(view_widget)

        # 4. 选项标签 (nav-options) 自动换行折叠区
        self.opt_widget = QWidget()
        self.opt_widget.setStyleSheet("background:transparent;")
        self._option_row = FlowLayout(self.opt_widget, margin=0, spacing=6)
        layout.addWidget(self.opt_widget)

        # 5. 点位列表 (nav-type-list)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        # 极简未来风滚动条：隐藏轨道/箭头，6px 纤细滑块 + 悬停高亮
        scroll.setStyleSheet("""
            QScrollArea {
                border: none;
                background: transparent;
            }
            QScrollBar:vertical {
                border: none;
                background: transparent;
                width: 6px;
                margin: 0px;
            }
            QScrollBar::handle:vertical {
                background: #2f3233;
                min-height: 30px;
                border-radius: 3px;
            }
            QScrollBar::handle:vertical:hover {
                background: #586669;
            }
            QScrollBar::handle:vertical:pressed {
                background: #9a9b9b;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                border: none;
                background: none;
                height: 0px;
            }
        """)

        self._list_widget = QWidget()
        self._list_widget.setStyleSheet("background:transparent;")
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(0, 0, 0, 30)  # 底部 30px 安全边距，防最后一行被截断
        self._list_layout.setSpacing(0)
        scroll.setWidget(self._list_widget)
        layout.addWidget(scroll)

    def _show_map_menu(self):
        menu = QMenu(self)

        # 深度定制 QMenu 样式，打造游戏风格
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {C['bg3']};
                color: {C['text_bright']};
                border: 1px solid {C['border']};
                border-radius: 6px;
                padding: 6px 0px;
            }}
            QMenu::item {{
                background-color: transparent;
                padding: 8px 28px 8px 20px;
                font-size: 13px;
                font-weight: bold;
                min-width: 110px;
            }}
            QMenu::item:selected {{
                background-color: {C['hover']};
                color: {C['white']};
            }}
        """)

        for m in _available_maps:
            a = menu.addAction(m['name'])
            a.triggered.connect(lambda checked, c=m['code']: self.map_selected.emit(c))

        # 在胶囊按钮左下方弹出，微调 4px 空隙
        pos = self.btn_map_switch.mapToGlobal(self.btn_map_switch.rect().bottomLeft())
        pos.setY(pos.y() + 4)
        menu.exec(pos)
        menu.deleteLater()

    def update_view_btns(self, view):
        act_atk = f"background:{C['red']}; color:white; border:none; border-radius:3px; font-size:13px; font-weight:bold;"
        act_def = f"background:{C['green']}; color:white; border:none; border-radius:3px; font-size:13px; font-weight:bold;"
        inact = f"background:transparent; color:{C['text_dim']}; border:none; font-size:13px;"

        if view == 'attack':
            self.btn_atk.setStyleSheet(act_atk)
            self.btn_def.setStyleSheet(inact)
        else:
            self.btn_def.setStyleSheet(act_def)
            self.btn_atk.setStyleSheet(inact)

    def _cat_btn_style(self, is_active):
        if is_active:
            return f"color:{C['text_bright']}; background:{C['border']}; border:none; padding:6px 14px; border-radius:14px; font-size:13px; font-weight:bold;"
        else:
            return f"color:{C['text_dim']}; background:transparent; border:1px solid {C['border']}; padding:6px 14px; border-radius:14px; font-size:13px;"

    def update_categories(self, categories, hidden_filters, current_view='attack'):
        """
        categories: [{name: '载具', items: [{name, num, icon}, ...]}, ...]
        由 MainWindow._build_dynamic_categories() 生成
        """
        self._nav_counts.clear()
        for cat in (categories or []):
            for item in cat.get('items', []):
                n = item.get('name', '')
                raw_num = item.get('num', 1)
                if isinstance(raw_num, str) and not raw_num.isdigit():
                    raw_num = 1
                self._nav_counts[n] = max(self._nav_counts.get(n, 0), int(raw_num))

        # ---- 重绘选项标签 ----
        while self._option_row.count():
            w = self._option_row.takeAt(0)
            if w.widget():
                w.widget().deleteLater()

        btn_all = QPushButton("全部")
        btn_all.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_all.setStyleSheet(self._cat_btn_style(len(hidden_filters) == 0))
        btn_all.clicked.connect(lambda checked: self.filter_changed.emit('all'))
        self._option_row.addWidget(btn_all)

        for cat in (categories or []):
            cname = cat['name']
            btn = QPushButton(cname)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(self._cat_btn_style(cname not in hidden_filters))
            btn.clicked.connect(lambda checked, c=cname: self.filter_changed.emit(c))
            self._option_row.addWidget(btn)

        # FlowLayout 自动排列对齐，不需要弹簧

        # ---- 重绘列表 ----
        while self._list_layout.count():
            w = self._list_layout.takeAt(0)
            if w.widget():
                w.widget().deleteLater()

        for cat in (categories or []):
            cname = cat['name']
            items = cat.get('items', [])

            # 过滤：统计数量为0且仅有一个纯占位项的组跳过（数量>0才显示）
            valid_items = []
            for item in items:
                iname = item['name']
                count = self._nav_counts.get(iname, 0)
                if count > 0:
                    valid_items.append(item)

            if not valid_items:
                continue

            fgx = QLabel(cname)
            fgx.setStyleSheet(
                f"color:{C['text']}; font-size:14px; font-weight:bold; "
                f"background:transparent; padding:16px 4px 8px 4px; "
                f"border-bottom:1px solid {C['border']};"
            )
            self._list_layout.addWidget(fgx)

            for item in valid_items:
                iname = item['name']
                icon_key = item.get('icon', '')
                camp = item.get('camp', '')

                row = QWidget()
                row.setStyleSheet("background:transparent;")
                row.setCursor(Qt.CursorShape.PointingHandCursor)
                rl = QHBoxLayout(row)
                rl.setContentsMargins(4, 6, 8, 6)
                rl.setSpacing(12)

                wz_bg = QWidget()
                wz_bg.setFixedSize(34, 34)
                wz_bg.setStyleSheet("background:transparent;")

                wz_icon = QLabel(wz_bg)
                wz_icon.setGeometry(2, 2, 30, 30)
                pix = get_dynamic_icon(iname, camp, icon_key, current_view)
                if pix and not pix.isNull():
                    wz_icon.setPixmap(pix.scaled(30, 30,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation))
                else:
                    wz_icon.setText("●")
                    wz_icon.setStyleSheet(f"color:{C['gold']}; font-size:16px;")
                    wz_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)

                rl.addWidget(wz_bg)

                is_act = (iname not in hidden_filters) and (cname not in hidden_filters)
                wz_name = QLabel(iname)
                wz_name.setStyleSheet(
                    f"color:{C['text_bright'] if is_act else C['text']}; "
                    f"font-size:14px; background:transparent;"
                )
                rl.addWidget(wz_name, 1)

                row.mousePressEvent = lambda e, i=iname: self.filter_changed.emit(i)
                self._list_layout.addWidget(row)

        # 底部隐形弹簧：点位少时向上顶，点位多时缩为0且不破坏滚动条高度计算
        self._list_layout.addStretch()

    def set_map_name(self, name):
        self.lbl_map.setText(
            f"{name} <span style='color:#586669; font-size:11px; font-weight:normal;'>"
            f"( PC | 攻防模式 )</span>"
        )


# ============================================================
# 顶部悬浮区域切换组件 (修复布局塌陷重叠问题)
# ============================================================
class TopSectorWidget(QWidget):
    sector_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.num_sectors = 0
        self.current_sector = 0

        self.setStyleSheet("background:transparent; border:none;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)  # 严格控制上下两行的间距，防止互相遮挡
        # 强制悬浮窗严格根据内部按钮数量自动撑开宽度，彻底代替手动 adjustSize()
        layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)

        # --- 第一行：切换按钮区域 ---
        self.top_row = QWidget()
        self.top_layout = QHBoxLayout(self.top_row)
        self.top_layout.setContentsMargins(15, 10, 15, 0)
        self.top_layout.setSpacing(15)

        self.lbl_left_icon = QLabel("▽")
        self.lbl_left_icon.setStyleSheet("color:white; font-size:22px; font-weight:bold;")

        # 专属容器：只用来存放动态生成的 A B C 按钮和横线，保证外围结构不塌陷
        self.btn_container = QWidget()
        self.btn_layout = QHBoxLayout(self.btn_container)
        self.btn_layout.setContentsMargins(0, 0, 0, 0)
        self.btn_layout.setSpacing(6)

        self.lbl_right_icon = QLabel("◈")
        self.lbl_right_icon.setStyleSheet("color:white; font-size:24px; font-weight:bold;")

        self.top_layout.addWidget(self.lbl_left_icon)
        self.top_layout.addWidget(self.btn_container)
        self.top_layout.addWidget(self.lbl_right_icon)

        # --- 第二行：底部文字与箭头 ---
        self.bottom_row = QWidget()
        bottom_layout = QHBoxLayout(self.bottom_row)
        bottom_layout.setContentsMargins(8, 0, 8, 6)

        self.btn_prev = QPushButton("〈")
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.setStyleSheet("color:white; font-size:16px;")
        self.btn_prev.clicked.connect(self._prev_sector)

        self.lbl_sector_name = QLabel("区域A")
        self.lbl_sector_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_sector_name.setStyleSheet("color:#EECF79; font-size:15px; font-weight:bold; min-width:80px;")

        self.btn_next = QPushButton("〉")
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.setStyleSheet("color:white; font-size:16px;")
        self.btn_next.clicked.connect(self._next_sector)

        bottom_layout.addWidget(self.btn_prev)
        bottom_layout.addWidget(self.lbl_sector_name)
        bottom_layout.addWidget(self.btn_next)

        layout.addWidget(self.top_row, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.bottom_row, alignment=Qt.AlignmentFlag.AlignHCenter)

    def update_sectors(self, num, current):
        self.num_sectors = num
        self.current_sector = current

        # 安全地清空专属容器中的旧按钮，彻底避免与左右两侧图标打架
        while self.btn_layout.count():
            item = self.btn_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # 重新生成按钮
        for i in range(num):
            btn = QPushButton(chr(65 + i))
            btn.setFixedSize(32, 32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if i == current:
                btn.setStyleSheet("color:#00E676; border:2px solid #00E676; font-weight:bold; font-size:16px; border-radius:4px;")
            else:
                btn.setStyleSheet("color:white; border:2px solid white; font-weight:bold; font-size:16px; border-radius:4px;")
            btn.clicked.connect(lambda checked, idx=i: self._set_sector(idx))
            self.btn_layout.addWidget(btn)

            # 避开 QFrame 渲染 Bug：直接使用纯 QWidget 绘制实心线条
            if i < num - 1:
                line = QWidget()
                line.setFixedSize(30, 2)
                line.setStyleSheet("background-color: #586669;")
                self.btn_layout.addWidget(line)

        self.lbl_sector_name.setText(f"区域{chr(65 + current)}")
        self.btn_prev.setDisabled(current <= 0)
        self.btn_next.setDisabled(current >= num - 1)

    def _set_sector(self, idx):
        if idx != self.current_sector:
            self.sector_changed.emit(idx)

    def _prev_sector(self):
        if self.current_sector > 0:
            self._set_sector(self.current_sector - 1)

    def _next_sector(self):
        if self.current_sector < self.num_sectors - 1:
            self._set_sector(self.current_sector + 1)


# ============================================================
# 自定义组件：内联编辑的缩放倍率输入框
# ============================================================
class ZoomLineEdit(QLineEdit):
    def focusInEvent(self, event):
        super().focusInEvent(event)
        # 获焦时：去掉 "x"，方便直接编辑纯数字
        current_text = self.text().replace('x', '').strip()
        self.setText(current_text)
        # 延迟全选文本，确保鼠标点击事件结束后执行，做到一键覆盖输入
        QTimer.singleShot(0, self.selectAll)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        # 失焦时：如果用户没有按回车而是点到了旁边，确保视觉上恢复带 "x" 的状态
        if 'x' not in self.text() and self.text().strip():
            self.setText(f"{self.text()}x")


# ============================================================
# 地图视图
# ============================================================
class MapView(QGraphicsView):
    deployment_changed = Signal()  # 通知主窗口发生了部署动作

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self.setOptimizationFlags(
            QGraphicsView.OptimizationFlag.DontSavePainterState |
            QGraphicsView.OptimizationFlag.DontAdjustForAntialiasing
        )
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(f"background:{C['bg']}; border:none;")

        # ── 移动端触控改造：激活触摸事件与捏合手势 ──
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.viewport().grabGesture(Qt.GestureType.PinchGesture)

        # 开启接收拖拽事件（小队图标）
        self.setAcceptDrops(True)

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item = None

        self._zoom_input = ZoomLineEdit(self)
        self._zoom_input.setFixedWidth(75)  # 固定宽度防止输入时左右抖动
        self._zoom_input.setMaxLength(6)    # 防止输入过长乱码
        self._zoom_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._zoom_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: rgba(16, 24, 28, 180);
                color: {C['text_bright']};
                border: 2px solid {C['border']};
                border-radius: 6px;
                padding: 7px 9px;
                font-size: 14px;
                font-weight: bold;
            }}
            QLineEdit:focus {{
                border: 2px solid {C['white']};
                color: {C['white']};
                background-color: rgba(16, 24, 28, 220);
            }}
        """)
        self._zoom_input.editingFinished.connect(self._apply_custom_zoom)
        self._zoom_input.hide()

        # ── 画笔与连线状态 (统一管理小队与载具) ──────────
        self.selected_brush_data = None   # ('squad', letter, color) 或 ('vehicle', icon_key, zh_name)
        self.last_brush_markers = {}      # { 'squad_A': Item, 'vehicle_aakfc': Item }
        self.lines = []                   # QGraphicsLineItem 列表

        # 自由绘制及图形状态追踪
        self._current_freehand_path = None
        self._current_freehand_item = None
        self._current_arrow_item = None
        self._current_area_item = None

        # ── 撤销/恢复 历史栈 ──────────
        self._history = []
        self._history_idx = -1
        self._is_restoring = False
        self.deployment_changed.connect(self.save_history_state)

    # ── 统一画笔状态管理 ──────────
    def set_brush(self, data):
        """统一管理所有的笔刷装备状态，并同步 UI (光标、按钮、悬浮窗)"""
        self.selected_brush_data = data
        main_window = self.window()

        # ── 解决滑动与绘图冲突：持有画笔时锁定地图拖拽，空手时恢复滑动 ──
        if data is not None:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
        else:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

        if data and data[0] in ('freehand', 'arrow', 'area'):
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
            if data[0] == 'freehand' and hasattr(main_window, 'deploy_sidebar'):
                main_window.deploy_sidebar.set_pen_active_style(True)
        else:
            self.viewport().unsetCursor()
            if hasattr(main_window, 'deploy_sidebar'):
                main_window.deploy_sidebar.set_pen_active_style(False)
                # 同步恢复图形工具状态
                if hasattr(main_window.deploy_sidebar, 'graphics_panel') and not main_window.deploy_sidebar.graphics_panel.isHidden():
                    main_window.deploy_sidebar._toggle_graphics_panel()
            if hasattr(main_window, 'pen_settings_widget'):
                main_window.pen_settings_widget.hide()

    def _update_zoom_label(self):
        t = self.transform()
        scale = t.m11()
        ref = getattr(self, '_ref_scale', 1.0)
        actual_zoom = scale / ref if ref > 0 else 1.0

        # 仅在非编辑状态下更新文字，防止覆盖用户正在输入的内容
        if not self._zoom_input.hasFocus():
            self._zoom_input.setText(f"{actual_zoom:.1f}x")

        self._zoom_input.show()

        # 触发主窗口重绘以自动对齐到时钟左侧
        if hasattr(self.window(), 'update_overlay_positions'):
            self.window().update_overlay_positions()

    def _apply_custom_zoom(self):
        """处理用户在文本框内的手动输入"""
        text = self._zoom_input.text().replace('x', '').strip()
        if not text:
            self._update_zoom_label()
            return

        try:
            # 限制输入倍率在 0.1 到 20.0 之间
            new_zoom = float(text)
            new_zoom = max(0.1, min(new_zoom, 20.0))

            t = self.transform()
            current_scale = t.m11()
            ref = getattr(self, '_ref_scale', 1.0)

            desired_scale = new_zoom * ref
            factor = desired_scale / current_scale

            self.scale(factor, factor)
        except ValueError:
            pass  # 用户输入了非数字的无效字符，直接忽略

        # 取消输入框焦点，并刷新正确格式的显示
        self._zoom_input.clearFocus()
        self._update_zoom_label()

    # ── 拖拽事件（接收小队 + 载具 + 工事图标） ──────────
    def dragEnterEvent(self, event):
        if event.mimeData().hasText():
            text = event.mimeData().text()
            if text.startswith("squad:") or text.startswith("vehicle:") or text.startswith("fort:"):
                event.acceptProposedAction()
                return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasText():
            text = event.mimeData().text()
            if text.startswith("squad:") or text.startswith("vehicle:") or text.startswith("fort:"):
                event.acceptProposedAction()
                return
        super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasText():
            text = event.mimeData().text()
            scene_pos = self.mapToScene(event.position().toPoint())

            if text.startswith("squad:"):
                data = text.split(":", 2)
                if len(data) >= 3:
                    letter, color = data[1], data[2]
                    self.set_brush(('squad', letter, color))
                    self._add_squad_marker(letter, color, scene_pos)
                    event.acceptProposedAction()
                    return

            elif text.startswith("vehicle:"):
                data = text.split(":", 2)
                if len(data) >= 3:
                    icon_key, zh_name = data[1], data[2]
                    self.set_brush(('vehicle', icon_key, zh_name))
                    self._add_vehicle_marker(icon_key, zh_name, scene_pos)
                    event.acceptProposedAction()
                    return

            elif text.startswith("fort:"):
                data = text.split(":", 2)
                if len(data) >= 3:
                    icon_key, zh_name = data[1], data[2]
                    # 工事：仅放置，不设画笔（无连续部署、无连线）
                    marker = FortMarkerItem(icon_key, zh_name)
                    marker.setPos(scene_pos)
                    self._scene.addItem(marker)
                    event.acceptProposedAction()
                    self.deployment_changed.emit()
                    return
        super().dropEvent(event)

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())

        # 右键点击
        if event.button() == Qt.MouseButton.RightButton:
            if isinstance(item, (SquadMarkerItem, VehicleMarkerItem, FortMarkerItem, FloatingTextItem, DeployDetailTextItem, FreehandPathItem, ArrowPathItem, AreaRectItem)):
                super().mousePressEvent(event)
                return

            # 空白处右键：统一取消当前手里的画笔/图标
            self.set_brush(None)
            self._show_long_press_menu(event)
            super().mousePressEvent(event)
            return

        # 左键：移动端启动长按定时器（替代右键）
        if event.button() == Qt.MouseButton.LeftButton:
            if IS_ANDROID:
                if hasattr(self, '_long_press_timer') and self._long_press_timer.isActive():
                    self._long_press_timer.stop()
                    self._long_press_timer.deleteLater()
                self._long_press_timer = QTimer()
                self._long_press_timer.setSingleShot(True)
                self._long_press_timer.timeout.connect(lambda: self._on_map_long_press(event))
                self._long_press_timer.start(500)

            if not isinstance(item, (SquadMarkerItem, VehicleMarkerItem, FortMarkerItem, FloatingTextItem, DeployDetailTextItem, ArrowPathItem, AreaRectItem)) \
               and getattr(self, 'selected_brush_data', None):
                brush_type = self.selected_brush_data[0]
                scene_pos = self.mapToScene(event.position().toPoint())

                if brush_type == 'freehand':
                    self._current_freehand_path = QPainterPath(scene_pos)
                    color = self.selected_brush_data[1]
                    width = self.selected_brush_data[2] if len(self.selected_brush_data) > 2 else 3
                    self._current_freehand_item = FreehandPathItem(self._current_freehand_path, color, width)
                    self._scene.addItem(self._current_freehand_item)
                    return  # 拦截拖拽，防止画线时地图跟着动
                elif brush_type == 'arrow':
                    self._current_arrow_item = ArrowPathItem(scene_pos, self.selected_brush_data[1])
                    self._scene.addItem(self._current_arrow_item)
                    return
                elif brush_type == 'area':
                    self._current_area_item = AreaRectItem(scene_pos, self.selected_brush_data[1])
                    self._scene.addItem(self._current_area_item)
                    return

                elif brush_type == 'squad':
                    self._add_squad_marker(self.selected_brush_data[1], self.selected_brush_data[2], scene_pos)
                elif brush_type == 'vehicle':
                    self._add_vehicle_marker(self.selected_brush_data[1], self.selected_brush_data[2], scene_pos)
                elif brush_type == 'fort':
                    marker = FortMarkerItem(self.selected_brush_data[1], self.selected_brush_data[2])
                    marker.setPos(scene_pos)
                    self._scene.addItem(marker)
                    self.deployment_changed.emit()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if getattr(self, '_current_freehand_item', None) is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            self._current_freehand_path.lineTo(scene_pos)
            self._current_freehand_item.setPath(self._current_freehand_path)
            return
        if getattr(self, '_current_arrow_item', None) is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            self._current_arrow_item.set_end_pos(scene_pos)
            return
        if getattr(self, '_current_area_item', None) is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            self._current_area_item.set_end_pos(scene_pos)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        # 移动端：提前松手取消长按判定
        if hasattr(self, '_long_press_timer') and self._long_press_timer.isActive():
            self._long_press_timer.stop()

        if getattr(self, '_current_freehand_item', None) is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self._current_freehand_item = None
                self._current_freehand_path = None
                self.deployment_changed.emit()
                return
        if getattr(self, '_current_arrow_item', None) is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self._current_arrow_item = None
                self.deployment_changed.emit()
                return
        if getattr(self, '_current_area_item', None) is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self._current_area_item.finish_creation()
                self._current_area_item = None
                self.deployment_changed.emit()
                return
        super().mouseReleaseEvent(event)

    # ── 长按替代右键 (移动端) ──
    def _show_long_press_menu(self, event):
        """空白处长按：取消画笔 + 弹出详细部署菜单"""
        menu = QMenu()
        menu.setStyleSheet(MENU_STYLESHEET)
        detail_action = menu.addAction("详细部署")
        action = menu.exec(event.globalPosition().toPoint())
        menu.deleteLater()

        if action == detail_action:
            scene_pos = self.mapToScene(event.position().toPoint())
            floating_text = FloatingTextItem()
            floating_text.setPos(scene_pos.x() - 90, scene_pos.y() - 20)
            self._scene.addItem(floating_text)
            floating_text.show()
            self._scene.setFocusItem(floating_text)
            self.deployment_changed.emit()

    def _on_map_long_press(self, event):
        """移动端长按空白处：取消画笔 + 弹出详细部署菜单"""
        item = self.itemAt(event.position().toPoint())
        # 如果按在了标记物上，由标记物自己的长按处理
        if isinstance(item, (SquadMarkerItem, VehicleMarkerItem, FortMarkerItem, FloatingTextItem,
                             DeployDetailTextItem, FreehandPathItem, ArrowPathItem, AreaRectItem)):
            return
        self.set_brush(None)
        self._show_long_press_menu(event)

    # ── 快照级 撤销/恢复系统 ──────────

    def save_history_state(self, force=False):
        """保存当前部署状态到历史栈 (由 deployment_changed 触发)"""
        if self._is_restoring and not force:
            return

        state = self.get_deployment_state()
        state_json = json.dumps(state)

        # 智能去重防抖：如果状态跟栈顶一样，忽略
        if not force and self._history_idx >= 0:
            if self._history[self._history_idx] == state_json:
                return

        # 阶段性截断：如果撤销后再画新东西，丢弃未来的恢复记录
        if self._history_idx < len(self._history) - 1:
            self._history = self._history[:self._history_idx + 1]

        self._history.append(state_json)
        # 限制 50 步防爆内存
        if len(self._history) > 50:
            self._history.pop(0)
        else:
            self._history_idx += 1

        self.update_undo_redo_ui()

    def undo(self):
        if self._history_idx > 0:
            self._history_idx -= 1
            self._is_restoring = True
            state = json.loads(self._history[self._history_idx])
            self.set_deployment_state(state)
            self.deployment_changed.emit()
            self._is_restoring = False
            self.update_undo_redo_ui()

    def redo(self):
        if self._history_idx < len(self._history) - 1:
            self._history_idx += 1
            self._is_restoring = True
            state = json.loads(self._history[self._history_idx])
            self.set_deployment_state(state)
            self.deployment_changed.emit()
            self._is_restoring = False
            self.update_undo_redo_ui()

    def update_undo_redo_ui(self):
        main_window = self.window()
        if hasattr(main_window, 'deploy_sidebar'):
            can_undo = self._history_idx > 0
            can_redo = self._history_idx < len(self._history) - 1
            main_window.deploy_sidebar.set_undo_redo_state(can_undo, can_redo)

    def clear_deployment(self):
        """精准清除玩家的所有部署物，但绝对保留官方底图与据点"""
        items_to_remove = []
        for item in self._scene.items():
            if isinstance(item, (SquadMarkerItem, VehicleMarkerItem, FortMarkerItem,
                                 FreehandPathItem, ArrowPathItem, AreaRectItem,
                                 FloatingTextItem, DeployDetailTextItem)):
                items_to_remove.append(item)
        for line in getattr(self, 'lines', []):
            if line.scene() == self._scene:
                items_to_remove.append(line)

        for item in set(items_to_remove):
            self._scene.removeItem(item)

        self.last_brush_markers.clear()
        self.lines.clear()

    def get_deployment_state(self):
        """把当前画布上玩家画的全部东西转化为纯净的 JSON 字典"""
        state = {
            'chains': {}, 'forts': [], 'freehands': [],
            'arrows': [], 'areas': [], 'floating_texts': [], 'detail_texts': []
        }
        marker_to_id = {}

        for item in self._scene.items():
            if isinstance(item, (SquadMarkerItem, VehicleMarkerItem)):
                # 仅从起点寻迹以保证连线的顺序
                if getattr(item, 'prev_node', None) is None:
                    chain = []
                    curr = item
                    idx = 0
                    while curr:
                        m_id = curr.get_marker_id()
                        chain.append({
                            'pos': (curr.pos().x(), curr.pos().y()),
                            'type': 'squad' if isinstance(curr, SquadMarkerItem) else 'vehicle',
                            'letter': getattr(curr, 'letter', None),
                            'color': getattr(curr, 'color', None),
                            'icon_key': getattr(curr, 'icon_key', None),
                            'zh_name': getattr(curr, 'zh_name', None),
                        })
                        marker_to_id[curr] = (m_id, idx)
                        curr = getattr(curr, 'next_node', None)
                        idx += 1
                    m_id = item.get_marker_id()
                    state['chains'][m_id] = chain

            elif isinstance(item, FortMarkerItem):
                state['forts'].append({
                    'icon_key': item.icon_key, 'zh_name': item.zh_name,
                    'pos': (item.pos().x(), item.pos().y())
                })
                marker_to_id[item] = ('fort', len(state['forts']) - 1)

            elif isinstance(item, FreehandPathItem):
                path = item.path()
                pts = [(path.elementAt(i).x, path.elementAt(i).y) for i in range(path.elementCount())]
                state['freehands'].append({
                    'pts': pts, 'color': item.pen().color().name(), 'width': item.pen().width()
                })

            elif isinstance(item, ArrowPathItem):
                state['arrows'].append({
                    'start': (item.start_pos.x(), item.start_pos.y()),
                    'end': (item.end_pos.x(), item.end_pos.y()),
                    'color': item.color, 'width': item.pen_width
                })

            elif isinstance(item, AreaRectItem):
                state['areas'].append({
                    'start': (item.start_pos.x(), item.start_pos.y()),
                    'end': (item.end_pos.x(), item.end_pos.y()),
                    'color': item.base_color.name(),
                    'rect': (item._rect.x(), item._rect.y(), item._rect.width(), item._rect.height())
                })

            elif isinstance(item, FloatingTextItem):
                state['floating_texts'].append({
                    'html': item.toHtml(), 'pos': (item.pos().x(), item.pos().y())
                })

        for item in self._scene.items():
            if isinstance(item, DeployDetailTextItem):
                t_m = getattr(item, 'target_marker', None)
                if t_m in marker_to_id:
                    state['detail_texts'].append({
                        'html': item.toHtml(), 'target': marker_to_id[t_m]
                    })

        return state

    def set_deployment_state(self, state):
        """反序列化：秒删画布上的所有部署并用 JSON 精准重建还原"""
        self.clear_deployment()
        id_to_marker = {}

        # 自动重绘点与连线
        for m_id, chain in state.get('chains', {}).items():
            for idx, node in enumerate(chain):
                pos = QPointF(*node['pos'])
                if node['type'] == 'squad':
                    self._add_squad_marker(node['letter'], node['color'], pos)
                else:
                    self._add_vehicle_marker(node['icon_key'], node['zh_name'], pos)
                id_to_marker[(m_id, idx)] = self.last_brush_markers[m_id]

        for idx, f in enumerate(state.get('forts', [])):
            pos = QPointF(*f['pos'])
            marker = FortMarkerItem(f['icon_key'], f['zh_name'])
            marker.setPos(pos)
            self._scene.addItem(marker)
            id_to_marker[('fort', idx)] = marker

        for fh in state.get('freehands', []):
            pts = fh['pts']
            if not pts: continue
            path = QPainterPath(QPointF(*pts[0]))
            for pt in pts[1:]:
                path.lineTo(QPointF(*pt))
            item = FreehandPathItem(path, fh['color'], fh['width'])
            self._scene.addItem(item)

        for arr in state.get('arrows', []):
            item = ArrowPathItem(QPointF(*arr['start']), arr['color'], arr['width'])
            item.set_end_pos(QPointF(*arr['end']))
            self._scene.addItem(item)

        for area in state.get('areas', []):
            item = AreaRectItem(QPointF(*area['start']), area['color'])
            item.set_end_pos(QPointF(*area['end']))
            item._rect = QRectF(*area['rect'])
            item.is_creating = False
            item.update()
            self._scene.addItem(item)

        for ft in state.get('floating_texts', []):
            item = FloatingTextItem()
            item.setPos(QPointF(*ft['pos']))
            item.setHtml(ft['html'])
            self._scene.addItem(item)

        for dt in state.get('detail_texts', []):
            t_id = tuple(dt['target'])
            if t_id in id_to_marker:
                marker = id_to_marker[t_id]
                marker.show_detail_input()
                marker.detail_item.setHtml(dt['html'])
                marker.detail_item._adjust_position()

    def _add_squad_marker(self, letter, color, pos):
        """创建 SquadMarkerItem 并处理同字母连线"""
        marker = SquadMarkerItem(letter, color)
        marker.setPos(pos)
        self._scene.addItem(marker)

        marker_id = f"squad_{letter}"
        last_marker = self.last_brush_markers.get(marker_id)
        if last_marker:
            glow_color = QColor(color)
            glow_color.setAlpha(80)
            self._draw_connection_lines(last_marker, marker, glow_color, QColor(color))
        self.last_brush_markers[marker_id] = marker
        self.deployment_changed.emit()

    def _add_vehicle_marker(self, icon_key, zh_name, pos):
        """创建 VehicleMarkerItem 并处理同载具连线（白色）"""
        marker = VehicleMarkerItem(icon_key, zh_name)
        marker.setPos(pos)
        self._scene.addItem(marker)

        marker_id = f"vehicle_{icon_key}"
        last_marker = self.last_brush_markers.get(marker_id)
        if last_marker:
            # 载具连线：白色发光 + 白色实线
            glow_color = QColor(C['white'])
            glow_color.setAlpha(80)
            self._draw_connection_lines(last_marker, marker, glow_color, QColor(C['white']))
        self.last_brush_markers[marker_id] = marker
        self.deployment_changed.emit()

    def _draw_connection_lines(self, last_marker, marker, glow_color, core_color):
        """统一连线封装：发光底层 + 核心细线，绑定两端移动同步"""
        x1, y1 = last_marker.pos().x(), last_marker.pos().y()
        x2, y2 = marker.pos().x(), marker.pos().y()

        # 1. 发光层
        glow_line = QGraphicsLineItem(x1, y1, x2, y2)
        glow_pen = QPen(glow_color, 8, Qt.PenStyle.SolidLine)
        glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        glow_pen.setCosmetic(True)
        glow_line.setPen(glow_pen)
        glow_line.setZValue(89)
        self._scene.addItem(glow_line)

        # 2. 核心细线
        line = QGraphicsLineItem(x1, y1, x2, y2)
        pen = QPen(core_color, 2.5, Qt.PenStyle.SolidLine)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setCosmetic(True)
        line.setPen(pen)
        line.setZValue(90)
        self._scene.addItem(line)

        self.lines.extend([glow_line, line])
        last_marker.connected_lines.extend([
            {'line': glow_line, 'is_start': True},
            {'line': line, 'is_start': True}
        ])
        marker.connected_lines.extend([
            {'line': glow_line, 'is_start': False},
            {'line': line, 'is_start': False}
        ])

        # 双向链表：记录前后节点关系，供删除时自动重连
        last_marker.next_node = marker
        marker.prev_node = last_marker

    def delete_marker(self, marker):
        """删除标记并自动缝合上下游连线（双向链表算法）"""
        # 拔出标记时，一并销毁其游离在外的全局文本框
        if getattr(marker, 'detail_item', None) and marker.detail_item.scene():
            self._scene.removeItem(marker.detail_item)

        # 工事无链表，直接移除
        if isinstance(marker, FortMarkerItem):
            self._scene.removeItem(marker)
            return

        # 确定类型参数
        if isinstance(marker, SquadMarkerItem):
            marker_id = f"squad_{marker.letter}"
            glow_color = QColor(marker.color)
            glow_color.setAlpha(80)
            core_color = QColor(marker.color)
        elif isinstance(marker, VehicleMarkerItem):
            marker_id = f"vehicle_{marker.icon_key}"
            glow_color = QColor(C['white'])
            glow_color.setAlpha(80)
            core_color = QColor(C['white'])
        else:
            return

        prev_node = getattr(marker, 'prev_node', None)
        next_node = getattr(marker, 'next_node', None)

        # 1. 拔除该点身上所有连线
        lines_to_remove = [c['line'] for c in marker.connected_lines]
        for line in lines_to_remove:
            if line in self.lines:
                self.lines.remove(line)
            if line.scene() == self._scene:
                self._scene.removeItem(line)

        # 2. 清理邻居身上指向这些线的引用
        if prev_node:
            prev_node.connected_lines = [
                c for c in prev_node.connected_lines
                if c['line'] not in lines_to_remove
            ]
        if next_node:
            next_node.connected_lines = [
                c for c in next_node.connected_lines
                if c['line'] not in lines_to_remove
            ]

        # 3. 智能缝合
        if prev_node and next_node:
            # 中间点被删 → 前接后
            prev_node.next_node = next_node
            next_node.prev_node = prev_node
            self._draw_connection_lines(prev_node, next_node, glow_color, core_color)
        elif prev_node and not next_node:
            # 末尾被删 → 前驱变新末尾
            prev_node.next_node = None
            if self.last_brush_markers.get(marker_id) == marker:
                self.last_brush_markers[marker_id] = prev_node
        elif next_node and not prev_node:
            # 起点被删 → 后继变新起点（孤立）
            next_node.prev_node = None
        else:
            # 唯一节点被删 → 重置画笔记忆
            if self.last_brush_markers.get(marker_id) == marker:
                del self.last_brush_markers[marker_id]

        # 4. 从场景移除
        self._scene.removeItem(marker)
        self.deployment_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_zoom_label()

    def set_map_image(self, pixmap, reset=True):
        self._scene.clear()

        # 清空已销毁的 C++ 对象引用，防止切换地图后崩溃
        self.last_brush_markers.clear()
        self.set_brush(None)
        self.lines.clear()
        self._current_arrow_item = None
        self._current_area_item = None
        self._current_freehand_item = None
        self._current_freehand_path = None

        # 清空历史栈防跨图污染
        self._history.clear()
        self._history_idx = -1
        self.update_undo_redo_ui()

        self._pixmap_item = self._scene.addPixmap(pixmap)
        self._scene.setSceneRect(QRectF(pixmap.rect()))
        if reset:
            QTimer.singleShot(0, self.reset_view)
        else:
            self._update_zoom_label()

    def wheelEvent(self, event: QWheelEvent):
        factor = 1.15
        current_scale = self.transform().m11()
        if event.angleDelta().y() > 0:
            if current_scale < 50.0:
                self.scale(factor, factor)
        else:
            if current_scale > 0.05:
                self.scale(1 / factor, 1 / factor)
        self._update_zoom_label()

    # ── 双指捏合缩放 (移动端) ──
    def viewportEvent(self, event):
        if event.type() == QEvent.Type.Gesture:
            return self.gestureEvent(event)
        return super().viewportEvent(event)

    def gestureEvent(self, event):
        pinch = event.gesture(Qt.GestureType.PinchGesture)
        if pinch:
            scale_factor = pinch.scaleFactor()
            current_scale = self.transform().m11()
            new_scale = current_scale * scale_factor
            if 0.05 < new_scale < 50.0:
                self.scale(scale_factor, scale_factor)
            self._update_zoom_label()
            return True
        return False

    def reset_view(self):
        if self.viewport().width() > 10 and self.viewport().height() > 10:
            self.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            self._ref_scale = self.transform().m11()
            self.scale(3.0, 3.0)
            self._update_zoom_label()


# ============================================================
# 绘制辅助 — 动态类别着色
# ============================================================
def _point_color(p, view, name_to_cat):
    """根据物品类别和当前视角动态返回颜色 (友方绿，敌方红)"""
    name = p.get('name', '')
    camp = p.get('camp', '')

    # 1. 区域边框固定为白色
    if name == '区域' or p.get('isRegion'):
        return C['white']

    # 2. 判定该点位/载具属于哪一方
    is_attacker = ('进攻' in name) or ('进攻' in camp)
    is_defender = ('防守' in name) or ('防守' in camp)

    # 3. 动态阵营着色：看自己人是绿色，看敌人是红色
    if is_attacker:
        return C['green'] if view == 'attack' else C['red']
    if is_defender:
        return C['green'] if view == 'defend' else C['red']

    # 4. 据点颜色：攻方看据点是红色(待攻打)，守方看是绿色(待防守)
    cat = name_to_cat.get(name)
    if cat is None:
        cat = _guess_category(name)
    if cat == '据点':
        return C['red'] if view == 'attack' else C['green']

    # 5. 绝对中立的物资 (固定弹药箱、未分配阵营的载具等)
    return C['gold']


# ============================================================
# 主窗口 (v5.2: 动态分类系统)
# ============================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("部署工具")

        # 加载并设置软件图标
        icon_path = ROOT_DIR / "Delta_Force_Logo_CN.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.resize(1400, 900)
        self.setStyleSheet(f"background:{C['bg']};")

        self.current_code = _available_maps[0]['code'] if _available_maps else None
        self.current_sector = 0
        self.current_view = 'attack'
        self.hidden_filters = set()
        self.point_cache = []
        self._border_items = []
        self._marker_items = []

        # v5.2: 动态分类状态
        self.current_categories = []       # [{name, items}, ...]
        self.current_name_to_cat = {}      # {物品名 → 分类名}

        # ---- 中心 Widget 及 水平布局 ----
        self.central_widget = QWidget(self)
        self.setCentralWidget(self.central_widget)

        self.main_layout = QHBoxLayout(self.central_widget)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        # ---- 1. 中间：地图区 (最底层先创建，避免被悬浮抽屉遮挡) ----
        self.map_view = MapView(self.central_widget)
        self.main_layout.addWidget(self.map_view)

        # 未保存状态追踪
        self._unsaved_changes = False
        self.map_view.deployment_changed.connect(self._mark_unsaved)

        # ---- 2. 左侧：部署侧边栏 (悬浮抽屉，地图之后创建以确保在上层) ----
        self.deploy_sidebar = DeploySidebar(self.central_widget)
        # 不加入 main_layout，由 update_overlay_positions 控制悬浮定位
        self.deploy_sidebar.hide()  # 默认隐藏

        # ---- 3. 右侧：原分类点位侧边栏 (悬浮抽屉，地图之后创建以确保在上层) ----
        self.sidebar = Sidebar(self.central_widget)
        self.sidebar.map_selected.connect(self._on_map_selected)
        self.sidebar.sector_changed.connect(self._on_sector_changed)
        self.sidebar.view_changed.connect(self._on_view_changed)
        self.sidebar.filter_changed.connect(self._on_filter_changed)
        # 不加入 main_layout，由 update_overlay_positions 控制悬浮定位
        self.sidebar.hide()  # 默认隐藏

        # ---- 4. 顶部区域切换悬浮窗 ----
        self.top_sector_widget = TopSectorWidget(self.map_view)
        self.top_sector_widget.sector_changed.connect(self._on_sector_changed)

        # ---- 5. 折叠/展开 悬浮把手 (双侧) ----
        # 左侧把手 (控制部署侧边栏)
        self.btn_toggle_left = QPushButton("▶", self)  # 默认隐藏时箭头向右（提示展开）
        self.btn_toggle_left.setFixedSize(16, 60)
        self.btn_toggle_left.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_left.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['bg3']};
                color: {C['text_bright']};
                border: 1px solid {C['border']};
                border-left: none;
                border-top-right-radius: 8px;
                border-bottom-right-radius: 8px;
                font-size: 10px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {C['hover']}; }}
        """)
        self.btn_toggle_left.clicked.connect(self._toggle_left_sidebar)

        # 右侧把手 (控制原分类侧边栏)
        self.btn_toggle_right = QPushButton("◀", self)  # 默认隐藏时箭头向左（提示展开）
        self.btn_toggle_right.setFixedSize(16, 60)
        self.btn_toggle_right.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_right.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['bg3']};
                color: {C['text_bright']};
                border: 1px solid {C['border']};
                border-right: none;
                border-top-left-radius: 8px;
                border-bottom-left-radius: 8px;
                font-size: 10px;
                font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {C['hover']}; }}
        """)
        self.btn_toggle_right.clicked.connect(self._toggle_right_sidebar)

        # ---- 6. 左上角：实时时钟系统 ----
        self.lbl_clock = QLabel(self.map_view)
        self.lbl_clock.setStyleSheet(f"""
            background-color: rgba(16, 24, 28, 180);
            color: {C['text_bright']};
            border: 1px solid {C['border']};
            border-radius: 6px;
            padding: 8px 12px;
            font-size: 14px;
            font-weight: bold;
        """)
        self.lbl_clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self._update_clock)
        self.clock_timer.start(1000)  # 每秒刷新一次
        self._update_clock()  # 初始化立即调用，防止黑屏闪烁

        # ---- 7. 右下角：截图导出按钮 ----
        self.btn_screenshot = QPushButton("截图保存", self.map_view)
        self.btn_screenshot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_screenshot.setFixedSize(120, 40)
        self.btn_screenshot.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['bg3']};
                color: {C['text_bright']};
                border: 2px solid {C['border']};
                border-radius: 8px;
                font-size: 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {C['hover']};
                border: 2px solid {C['gold']};
                color: {C['gold']};
            }}
        """)
        self.btn_screenshot.clicked.connect(self._export_screenshot)

        # ---- 8. 左上角：画笔设置面板 (默认隐藏) ----
        self.pen_settings_widget = PenSettingsWidget(self.map_view, self.map_view)
        self.pen_settings_widget.hide()

        if self.current_code:
            self._load_map(self.current_code, self.current_sector)

        # 软件打开第一时间弹出加群提示
        QTimer.singleShot(100, self._show_welcome_dialog)

    def _show_welcome_dialog(self):
        """打开软件时的加群提示弹窗"""
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("重要通知")

        # 使用 HTML 标签将字体放大，并增加一定的边距
        msg_box.setText(
            "<div style='font-size: 22px; font-weight: bold; padding: 20px;'>"
            "Hcd招人，软件有问题，有好的建议和想加入的欢迎加群：942167705"
            "</div>"
        )

        # 保持暗黑风格背景和字体颜色
        msg_box.setStyleSheet(f"""
            QMessageBox {{
                background-color: {C['bg3']};
                border: 1px solid {C['border']};
            }}
            QLabel {{
                color: {C['text_bright']};
                background: transparent;
            }}
        """)

        # 自定义确认按钮并设置大一点的尺寸
        btn_ok = msg_box.addButton("确认", QMessageBox.ButtonRole.AcceptRole)
        btn_ok.setFixedSize(120, 40)
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['gold']};
                color: {C['bg']};
                border: none;
                border-radius: 6px;
                font-size: 16px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: #F0D990;
            }}
        """)

        msg_box.exec()

    # ── 时钟与截图 ──────────────────────────────

    def _update_clock(self):
        """刷新右上角实时时钟"""
        now = QDateTime.currentDateTime()
        time_str = now.toString("yyyy年MM月dd日  HH:mm:ss")
        self.lbl_clock.setText(time_str)
        self.lbl_clock.adjustSize()
        self.update_overlay_positions()  # 确保每秒都在正确位置

    def _export_screenshot(self, callback=None):
        """截取当前地图与部署内容并导出，支持异步回调"""
        if IS_ANDROID:
            pic_location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
            export_dir = Path(pic_location) / "三角洲地图助手"
        else:
            export_dir = USER_DATA_DIR / "截图"
        export_dir.mkdir(parents=True, exist_ok=True)

        now = QDateTime.currentDateTime()
        filename = f"部署地图_{self.current_code}_{now.toString('yyyyMMdd_HHmmss')}.png"
        filepath = export_dir / filename

        self.btn_screenshot.hide()
        QApplication.processEvents()

        pixmap = self.map_view.grab()
        pixmap.save(str(filepath), "PNG")

        self.btn_screenshot.show()

        # 标记当前已保存
        self._unsaved_changes = False

        self.btn_screenshot.setText("保存成功!")
        self.btn_screenshot.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['green']};
                color: {C['bg']};
                border: 2px solid {C['green']};
                border-radius: 8px;
                font-size: 14px;
                font-weight: bold;
            }}
        """)
        QTimer.singleShot(2000, lambda: self._reset_screenshot_btn())

        # 如果有后续动作，等待 1 秒后自动执行
        if callback:
            QTimer.singleShot(1000, callback)

    def _reset_screenshot_btn(self):
        """重置截图按钮的样式和文字"""
        self.btn_screenshot.setText("截图导出")
        self.btn_screenshot.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['bg3']};
                color: {C['text_bright']};
                border: 2px solid {C['border']};
                border-radius: 8px;
                font-size: 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {C['hover']};
                border: 2px solid {C['gold']};
                color: {C['gold']};
            }}
        """)

    # ── 存档与读取系统 (Save / Load) ──────────────────────

    def _show_styled_msgbox(self, title, text, buttons=QMessageBox.StandardButton.Ok):
        """统一风格的暗黑弹窗，避免静态呼叫导致文字看不清"""
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(title)
        msg_box.setText(text)
        msg_box.setStandardButtons(buttons)
        msg_box.setStyleSheet(f"""
            QMessageBox {{ background-color: {C['bg3']}; border: 1px solid {C['border']}; }}
            QLabel {{ color: {C['text_bright']}; background: transparent; font-size: 14px; min-width: 300px; min-height: 40px; }}
            QPushButton {{
                background-color: {C['bg2']}; color: {C['text_bright']};
                border: 1px solid {C['border']}; border-radius: 4px;
                padding: 6px 20px; font-size: 13px;
            }}
            QPushButton:hover {{ background-color: {C['hover']}; border: 1px solid {C['gold']}; color: {C['gold']}; }}
        """)
        return msg_box.exec()

    def save_deployment(self):
        """保存当前部署状态到存档文件"""
        save_dir = USER_DATA_DIR / "存档"
        save_dir.mkdir(parents=True, exist_ok=True)

        now = QDateTime.currentDateTime()

        # 从全局地图缓存中获取当前地图的中文名
        map_name = _map_cache.get(self.current_code, {}).get('name', self.current_code)

        default_name = f"部署存档_{map_name}_区域{chr(65+self.current_sector)}_{now.toString('yyyyMMdd_HHmmss')}.dfsave"
        default_path = str(save_dir / default_name)

        filepath, _ = QFileDialog.getSaveFileName(
            self, "保存部署存档", default_path, "Delta Force Save (*.dfsave);;All Files (*)"
        )

        if not filepath:
            return

        state = {
            "map_code": self.current_code,
            "sector": self.current_sector,
            "deployment_state": self.map_view.get_deployment_state()
        }

        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=2)

            self._show_styled_msgbox("保存成功", "已成功保存")
            self._unsaved_changes = False
        except Exception as e:
            self._show_styled_msgbox("保存失败", f"无法保存存档:\n{str(e)}")

    def load_deployment(self):
        """从存档文件完美读取部署状态"""
        if getattr(self, '_unsaved_changes', False):
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("未保存提示")
            msg_box.setText("部署未保存")

            # 使用换行符进行优化排版，防止文字过长被截断
            msg_box.setInformativeText("当前有未保存的部署改动，\n读取新存档将丢失当前进度。\n\n是否继续？")

            msg_box.setStyleSheet(f"""
                QMessageBox {{
                    background-color: {C['bg3']};
                    border: 1px solid {C['border']};
                }}
                QLabel {{
                    color: {C['text_bright']};
                    background: transparent;
                    font-size: 14px;
                    min-width: 260px;
                }}
            """)

            # 强制使用中文的"是"与"否"
            btn_yes = msg_box.addButton("是", QMessageBox.ButtonRole.YesRole)
            btn_no = msg_box.addButton("否", QMessageBox.ButtonRole.NoRole)

            # "是" (会丢失进度，属于警告操作，使用金色高亮)
            btn_yes.setStyleSheet(f"""
                QPushButton {{
                    background-color: {C['bg2']}; color: {C['gold']};
                    border: 1px solid {C['gold']}; border-radius: 4px;
                    padding: 6px 20px; font-size: 13px;
                }}
                QPushButton:hover {{ background-color: {C['gold']}; color: {C['bg']}; }}
            """)

            # "否" (安全操作，保持低调)
            btn_no.setStyleSheet(f"""
                QPushButton {{
                    background-color: {C['bg2']}; color: {C['text_bright']};
                    border: 1px solid {C['border']}; border-radius: 4px;
                    padding: 6px 20px; font-size: 13px;
                }}
                QPushButton:hover {{ background-color: {C['hover']}; border: 1px solid {C['text_dim']}; }}
            """)

            msg_box.exec()

            # 如果玩家点击了"否"，或者直接点了右上角的红叉关闭弹窗，则终止读取
            if msg_box.clickedButton() == btn_no or msg_box.clickedButton() is None:
                return

        save_dir = USER_DATA_DIR / "存档"
        save_dir.mkdir(parents=True, exist_ok=True)

        filepath, _ = QFileDialog.getOpenFileName(
            self, "读取部署存档", str(save_dir), "Delta Force Save (*.dfsave);;All Files (*)"
        )

        if not filepath:
            return

        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                state = json.load(f)

            map_code = state.get("map_code")
            sector = state.get("sector")
            deployment_state = state.get("deployment_state")

            if not map_code or sector is None or not deployment_state:
                raise ValueError("存档文件格式不正确或已损坏。")

            # 自动切换到存档所处的地图和对应区域
            if map_code != self.current_code or sector != self.current_sector:
                self.hidden_filters.clear()
                self._load_map(map_code, sector, reset_view=True)

            # 清除初始化地图时的基础状态，应用读入的快照
            self.map_view.set_deployment_state(deployment_state)

            # 强制把读取进来的状态作为历史栈的底端，重置撤销/恢复系统
            self.map_view._history.clear()
            self.map_view._history_idx = -1
            self.map_view.save_history_state(force=True)

            self._unsaved_changes = False

            # 右下角 Toast 提示
            if hasattr(self, 'btn_screenshot'):
                original_text = self.btn_screenshot.text()
                self.btn_screenshot.setText("存档读取成功!")
                self.btn_screenshot.setStyleSheet(f"""
                    QPushButton {{ background-color: {C['green']}; color: {C['bg']}; border: 2px solid {C['green']}; border-radius: 8px; font-size: 14px; font-weight: bold; }}
                """)
                QTimer.singleShot(2000, self._reset_screenshot_btn)

        except Exception as e:
            self._show_styled_msgbox("读取失败", f"无法读取存档，可能文件已损坏:\n{str(e)}")

    # ── 生命周期 ──────────────────────────────

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(10, self.update_overlay_positions)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(10, self.update_overlay_positions)

    def update_overlay_positions(self):
        # 安全边距 (移动端避开刘海屏/状态栏/底部手势条)
        SAFE_TOP = 60 if IS_ANDROID else 20
        SAFE_BOTTOM = 60 if IS_ANDROID else 20
        SAFE_SIDE = 30 if IS_ANDROID else 20

        # 顶部悬浮窗位置居中 (相对于 MapView)
        tw = self.top_sector_widget.width()
        self.top_sector_widget.move((self.map_view.width() - tw) // 2, SAFE_TOP)

        # 左上角画笔设置面板定位 (仅在未手动拖拽过时自动定位)
        if hasattr(self, 'pen_settings_widget') and not self.pen_settings_widget.isHidden():
            if not getattr(self.pen_settings_widget, '_user_dragged', False):
                self.pen_settings_widget.move(SAFE_SIDE, SAFE_TOP)

        # 右上角：缩放倍率 (左) + 实时时钟 (右)，样式统一并排
        if hasattr(self, 'lbl_clock'):
            # 1. 时钟靠最右侧
            clock_x = self.map_view.width() - self.lbl_clock.width() - SAFE_SIDE
            self.lbl_clock.move(clock_x, SAFE_TOP)

            # 2. 缩放输入框紧贴在时钟的左侧 (10像素间距)
            if hasattr(self.map_view, '_zoom_input') and self.map_view._zoom_input.isVisible():
                zoom_x = clock_x - self.map_view._zoom_input.width() - 10
                self.map_view._zoom_input.move(zoom_x, SAFE_TOP)

        # 右下角截图按钮定位 (避开底部手势条)
        if hasattr(self, 'btn_screenshot'):
            self.btn_screenshot.move(
                self.map_view.width() - self.btn_screenshot.width() - SAFE_SIDE,
                self.map_view.height() - self.btn_screenshot.height() - SAFE_BOTTOM
            )

        # ── 悬浮抽屉侧边栏定位 ──
        screen_w = self.width()
        screen_h = self.height()
        sidebar_w = int(screen_w * 0.65) if IS_ANDROID else 290

        self.deploy_sidebar.setFixedSize(sidebar_w, screen_h)
        self.sidebar.setFixedSize(sidebar_w, screen_h)
        self.deploy_sidebar.move(0, 0)
        self.sidebar.move(screen_w - sidebar_w, 0)

        # 悬浮按钮的 Y 轴居中
        btn_y = screen_h // 2 - self.btn_toggle_left.height() // 2

        # 更新左侧把手位置 (抽屉打开时贴着抽屉边缘，关闭时贴着屏幕边缘)
        if not self.deploy_sidebar.isHidden():
            self.btn_toggle_left.move(sidebar_w, btn_y)
        else:
            self.btn_toggle_left.move(0, btn_y)

        # 更新右侧把手位置
        if not self.sidebar.isHidden():
            self.btn_toggle_right.move(
                screen_w - sidebar_w - self.btn_toggle_right.width(), btn_y
            )
        else:
            self.btn_toggle_right.move(screen_w - self.btn_toggle_right.width(), btn_y)

    def _toggle_left_sidebar(self):
        if not self.deploy_sidebar.isHidden():
            self.deploy_sidebar.hide()
            self.btn_toggle_left.setText("▶")
        else:
            self.deploy_sidebar.show()
            self.deploy_sidebar.raise_()  # 强制置顶，防止被地图遮挡
            self.btn_toggle_left.setText("◀")
        QTimer.singleShot(10, self.update_overlay_positions)

    def _toggle_right_sidebar(self):
        if not self.sidebar.isHidden():
            self.sidebar.hide()
            self.btn_toggle_right.setText("◀")
        else:
            self.sidebar.show()
            self.sidebar.raise_()  # 强制置顶，防止被地图遮挡
            self.btn_toggle_right.setText("▶")
        QTimer.singleShot(10, self.update_overlay_positions)

    # ── 地图加载 ──────────────────────────────

    def _load_map(self, code, sector, reset_view=True):
        data = _map_cache.get(code)
        if not data:
            return
        self.point_cache = convert_points(data, sector)
        self.current_code = code
        self.current_sector = sector

        pixmap = self._load_pixmap(data['name'])
        if pixmap.isNull():
            return

        # 提前清空 Python 层追踪列表，防止 scene.clear() 后 RuntimeError
        self._border_items.clear()
        self._marker_items.clear()
        self.map_view.set_map_image(pixmap, reset=reset_view)
        self.sidebar.set_map_name(data['name'])

        self.top_sector_widget.update_sectors(data['sector'], sector)

        # 动态解析当前 sector 的分类
        nav_data = data.get('nav_region_info', []) or data.get('nav_region', [])
        nav_sector = nav_data[sector] if sector < len(nav_data) else []
        self.current_categories, self.current_name_to_cat = _build_dynamic_categories(nav_sector)

        self.sidebar.update_categories(self.current_categories, self.hidden_filters, self.current_view)
        self.sidebar.update_view_btns(self.current_view)
        self._draw_points(data, pixmap)

        # 保存初始化底图作为历史栈 0 号快照，为撤销兜底
        self.map_view.save_history_state(force=True)

        # 延迟计算居中位置：让新生成的按钮完全撑开宽度后再执行对齐
        QTimer.singleShot(10, self.update_overlay_positions)

    def _draw_points(self, data, pixmap):
        # 安全移除旧元素（_load_map 路径已提前清空 Python 列表，_refresh_view 路径正常移除）
        for item in self._border_items:
            self.map_view._scene.removeItem(item)
        for item in self._marker_items:
            self.map_view._scene.removeItem(item)
        self._border_items.clear()
        self._marker_items.clear()

        info = data.get('info', {})
        cx, cy = info.get('centerX', 0), info.get('centerY', 0)
        w, h = info.get('width', 100000), info.get('height', 100000)
        rot = info.get('rotate', False)
        img_w, img_h = pixmap.width(), pixmap.height()

        total_px = max(img_w, img_h)
        half = total_px / 2.0

        drawn = set()
        for point in self.point_cache:
            is_rz = point.get('isRegion') or point.get('name', '') == '区域'

            # v5.2: 动态分类查找 — 先用当前地图 nav 映射，找不到再用关键词回退
            name = point.get('name', '')
            cat = self.current_name_to_cat.get(name)
            if cat is None:
                cat = _guess_category(name)

            # 判断图标是否被隐藏 (边框始终绘制)
            icon_visible = True
            if not is_rz:
                if cat in self.hidden_filters or name in self.hidden_filters:
                    icon_visible = False

            wx, wy = point['wx'], point['wy']

            if rot:
                px_tile = half - (cy + wy) / h * half
                py_tile = half - (cx - wx) / w * half
            else:
                px_tile = half - (cx - wx) / w * half
                py_tile = half + (cy + wy) / h * half

            px = (px_tile / total_px) * img_w
            py = (py_tile / total_px) * img_h

            color = QColor(_point_color(point, self.current_view, self.current_name_to_cat))

            if not is_rz and icon_visible:
                icon_name = point.get('icon', '')
                camp = point.get('camp', '')
                icon = get_dynamic_icon(name, camp, icon_name, self.current_view)
                if icon and not icon.isNull():
                    size = 28
                    scaled = icon.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    item = QGraphicsPixmapItem(scaled)
                    item.setOffset(-size / 2, -size / 2)
                else:
                    item = QGraphicsEllipseItem(-6, -6, 12, 12)
                    item.setBrush(QBrush(color))
                    ellipse_pen = QPen(QColor(C['white']), 2)
                    ellipse_pen.setCosmetic(True)
                    item.setPen(ellipse_pen)
                item.setPos(px, py)
                item.setZValue(10)
                self.map_view._scene.addItem(item)
                self._marker_items.append(item)

            border = point.get('border', [])
            if border and len(border) >= 3:
                key = tuple((int(bx), int(by)) for bx, by in border)
                if key in drawn:
                    continue
                drawn.add(key)
                poly = QPolygonF()
                for bx, by in border:
                    if rot:
                        bpx_tile = half - (cy + by) / h * half
                        bpy_tile = half - (cx - bx) / w * half
                    else:
                        bpx_tile = half - (cx - bx) / w * half
                        bpy_tile = half + (cy + by) / h * half

                    bpx = (bpx_tile / total_px) * img_w
                    bpy = (bpy_tile / total_px) * img_h
                    poly.append(QPointF(bpx, bpy))
                border_item = QGraphicsPolygonItem(poly)
                border_pen = QPen(color, 3)
                border_pen.setCosmetic(True)
                border_item.setPen(border_pen)
                border_item.setBrush(QBrush())
                border_item.setZValue(5)
                self.map_view._scene.addItem(border_item)
                self._border_items.append(border_item)

        # v5.3: 去掉金色 map_border（大地图物理边界框），保留 sector 白色区域边框即可

    # ── 交互回调 ──────────────────────────────

    def _on_map_selected(self, code):
        if code != self.current_code:
            self.current_sector = 0
            self.hidden_filters.clear()
            self._load_map(code, self.current_sector, reset_view=True)
            self._unsaved_changes = False  # 切换地图后重置状态

    def _mark_unsaved(self):
        """收到地图部署变动的通知，标记为未保存"""
        self._unsaved_changes = True


    def _on_sector_changed(self, sector):
        # 相同区域不处理
        if sector == self.current_sector:
            return

        # 如果有未保存的部署改动，拦截并弹窗
        if getattr(self, '_unsaved_changes', False):
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("未保存提示")

            # 纯文本，无 HTML，避免系统渲染底色
            msg_box.setText("部署未保存")
            msg_box.setInformativeText("是否需要在切换区域前，先进行截图或保存？")

            msg_box.setStyleSheet(f"""
                QMessageBox {{
                    background-color: {C['bg3']};
                    border: 1px solid {C['border']};
                }}
                QLabel {{
                    color: {C['text_bright']};
                    background: transparent;
                    font-size: 14px;
                    min-width: 250px;
                    min-height: 20px;
                }}
            """)

            # 依次添加 截图、保存、否 三个按钮
            btn_screenshot = msg_box.addButton("截图", QMessageBox.ButtonRole.ActionRole)
            btn_save = msg_box.addButton("保存", QMessageBox.ButtonRole.ActionRole)
            btn_no = msg_box.addButton("否", QMessageBox.ButtonRole.RejectRole)

            # 截图和保存按钮统一使用高亮（金色）样式
            action_style = f"""
                QPushButton {{
                    background-color: {C['bg2']};
                    color: {C['gold']};
                    border: 1px solid {C['gold']};
                    border-radius: 4px;
                    padding: 6px 20px;
                    font-size: 13px;
                }}
                QPushButton:hover {{
                    background-color: {C['gold']};
                    color: {C['bg']};
                }}
            """
            btn_screenshot.setStyleSheet(action_style)
            btn_save.setStyleSheet(action_style)

            # "否" 按钮保持低调的常规样式
            btn_no.setStyleSheet(f"""
                QPushButton {{
                    background-color: {C['bg2']};
                    color: {C['text_bright']};
                    border: 1px solid {C['border']};
                    border-radius: 4px;
                    padding: 6px 20px;
                    font-size: 13px;
                }}
                QPushButton:hover {{
                    background-color: {C['hover']};
                    border: 1px solid {C['text_dim']};
                }}
            """)

            btn_screenshot.clearFocus()

            msg_box.exec()
            clicked = msg_box.clickedButton()

            # 对应按钮的点击处理逻辑
            if clicked == btn_screenshot:
                # 截图并在一秒后自动切换
                self._export_screenshot(callback=lambda: self._do_sector_switch(sector))
                return
            elif clicked == btn_save:
                # 呼出保存文件对话框
                self.save_deployment()
                # 只有在保存成功的情况下，才自动切换
                if not getattr(self, '_unsaved_changes', True):
                    self._do_sector_switch(sector)
                return
            elif clicked == btn_no:
                # 选了"否"，直接强行切换区域，舍弃当前改动
                self._do_sector_switch(sector)
                return
            else:
                # 点击了弹窗右上角的红叉关闭窗口，视为取消操作
                return

        # 无未保存改动，直接切换
        self._do_sector_switch(sector)

    def _do_sector_switch(self, sector):
        """实际执行点位地图切换的底层方法"""
        self.hidden_filters.clear()
        self._load_map(self.current_code, sector, reset_view=False)
        self._unsaved_changes = False  # 切换后重置干净状态

    def _on_view_changed(self, view):
        if view != self.current_view:
            self.current_view = view
            self.sidebar.update_view_btns(view)
            self.sidebar.update_categories(self.current_categories, self.hidden_filters, view)
            self._refresh_view()

    def _on_filter_changed(self, cat):
        if cat == 'all':
            self.hidden_filters.clear()
        else:
            if cat in self.hidden_filters:
                self.hidden_filters.remove(cat)
            else:
                self.hidden_filters.add(cat)

        # 筛选变化只需更新侧边栏按钮状态、重绘地图，不需要重建分类
        self.sidebar.update_categories(self.current_categories, self.hidden_filters, self.current_view)
        self._refresh_view()

    def _refresh_view(self):
        """重绘点位（筛选/视角切换时调用）。直接复用已加载的地图 pixmap，0 磁盘 I/O。"""
        data = _map_cache.get(self.current_code)
        if data and self.map_view._pixmap_item:
            pixmap = self.map_view._pixmap_item.pixmap()
            if not pixmap.isNull():
                self._draw_points(data, pixmap)

    @staticmethod
    def _load_pixmap(map_name):
        # 移动端：使用 QImageReader 缩放加载，4096→2048 减少 75% 内存
        for ext in ("_攻防模式.png", ".png"):
            path = str(MAPS_DIR / f"{map_name}{ext}")
            if Path(path).exists():
                break
        else:
            return QPixmap()
        if IS_ANDROID:
            reader = QImageReader(path)
            reader.setScaledSize(QSize(2048, 2048))
            p = QPixmap.fromImage(reader.read())
        else:
            p = QPixmap(path)
        return p

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_0:
            self.map_view.reset_view()
        super().keyPressEvent(event)


# ============================================================
# 启动
# ============================================================
def main():
    print("=" * 50)
    print("  三角洲行动 地图查看器 v5.2 (PySide6)")
    print("  动态分类系统 — 每张地图读取自身 nav_region_info")
    print("=" * 50)

    app = QApplication(sys.argv)
    app.setStyle('Fusion')

    load_all_maps()
    load_icons()
    print(f"[数据] {len(_available_maps)} 张地图, {len(_icon_pixmaps)} 个图标")

    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
