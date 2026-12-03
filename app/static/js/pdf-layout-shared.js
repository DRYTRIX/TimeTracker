/**
 * Shared helpers for invoice + quote PDF Konva layout editors (Phase 3 modularization).
 * Loaded via <script src=".../pdf-layout-shared.js"> before each template's inline editor script.
 */
(function (global) {
    'use strict';

    var PAGE_SIZE_DIMENSIONS = {
        A4: { width: 595, height: 842 },
        Letter: { width: 612, height: 792 },
        Legal: { width: 612, height: 1008 },
        A3: { width: 842, height: 1191 },
        A5: { width: 420, height: 595 },
        Tabloid: { width: 792, height: 1224 }
    };

    function resolveCurrentPageSize() {
        var sel = global.document && global.document.getElementById('page-size-selector');
        var cfg = global.PDF_LAYOUT_CONFIG || {};
        return (sel && sel.value) || cfg.currentPageSize || 'A4';
    }

    function getPageDimensions(pageSizeKey) {
        var key = pageSizeKey || resolveCurrentPageSize();
        return PAGE_SIZE_DIMENSIONS[key] || PAGE_SIZE_DIMENSIONS.A4;
    }

    function getElementBoundingBox(element) {
        if (!element) return null;

        var box = element.getClientRect();
        var x = element.x();
        var y = element.y();
        var width = box.width || element.width() || 0;
        var height = box.height || element.height() || 0;

        if (element.className === 'Group' || (typeof element.getType === 'function' && element.getType() === 'Group')) {
            var groupBox = element.getClientRect();
            return {
                x: groupBox.x,
                y: groupBox.y,
                width: groupBox.width,
                height: groupBox.height,
                right: groupBox.x + groupBox.width,
                bottom: groupBox.y + groupBox.height
            };
        }

        return {
            x: x,
            y: y,
            width: width,
            height: height,
            right: x + width,
            bottom: y + height
        };
    }

    function checkPageBoundaries(element, pageSizeKey) {
        var dimensions = getPageDimensions(pageSizeKey);
        var pageWidth = dimensions.width;
        var pageHeight = dimensions.height;

        var box = getElementBoundingBox(element);
        if (!box) {
            return {
                isValid: true,
                overflowLeft: 0,
                overflowRight: 0,
                overflowTop: 0,
                overflowBottom: 0
            };
        }

        var overflowLeft = Math.max(0, -box.x);
        var overflowRight = Math.max(0, box.right - pageWidth);
        var overflowTop = Math.max(0, -box.y);
        var overflowBottom = Math.max(0, box.bottom - pageHeight);
        var isValid =
            overflowLeft === 0 &&
            overflowRight === 0 &&
            overflowTop === 0 &&
            overflowBottom === 0;

        return {
            isValid: isValid,
            overflowLeft: overflowLeft,
            overflowRight: overflowRight,
            overflowTop: overflowTop,
            overflowBottom: overflowBottom,
            box: box
        };
    }

    function checkOverlaps(element, allElements) {
        if (!element || !allElements) return [];

        var elementBox = getElementBoundingBox(element);
        if (!elementBox) return [];

        var overlaps = [];
        for (var i = 0; i < allElements.length; i++) {
            var otherElement = allElements[i];
            var elementName = otherElement.attrs && otherElement.attrs.name;
            if (
                otherElement === element ||
                elementName === 'background' ||
                elementName === 'page-border' ||
                elementName === 'smart-guide' ||
                otherElement.className === 'Transformer'
            ) {
                continue;
            }

            var otherBox = getElementBoundingBox(otherElement);
            if (!otherBox) continue;

            var intersects = !(
                elementBox.right < otherBox.x ||
                elementBox.x > otherBox.right ||
                elementBox.bottom < otherBox.y ||
                elementBox.y > otherBox.bottom
            );

            if (intersects) {
                var overlapX = Math.max(
                    0,
                    Math.min(elementBox.right, otherBox.right) - Math.max(elementBox.x, otherBox.x)
                );
                var overlapY = Math.max(
                    0,
                    Math.min(elementBox.bottom, otherBox.bottom) - Math.max(elementBox.y, otherBox.y)
                );
                overlaps.push({
                    element: otherElement,
                    overlapArea: overlapX * overlapY,
                    overlapX: overlapX,
                    overlapY: overlapY
                });
            }
        }

        return overlaps;
    }

    function snapCoordToGrid(value, gridSize) {
        var gs = gridSize > 0 ? gridSize : 10;
        return Math.round(value / gs) * gs;
    }

    function snapPointToGrid(x, y, gridSize) {
        return {
            x: snapCoordToGrid(x, gridSize),
            y: snapCoordToGrid(y, gridSize)
        };
    }

    function keyboardNudgeStep(options) {
        var snapToGrid = options && options.snapToGrid;
        var gridSize = (options && options.gridSize) || 10;
        var shiftKey = !!(options && options.shiftKey);
        if (snapToGrid) return shiftKey ? gridSize * 5 : gridSize;
        return shiftKey ? 10 : 1;
    }

    function isPdfLocked(node) {
        return !!(node && node.getAttr && node.getAttr('pdfLocked'));
    }

    function isPdfHidden(node) {
        return !!(node && node.getAttr && node.getAttr('pdfHidden'));
    }

    function clearGuideLines(layer) {
        if (!layer || !layer.find) return;
        layer.find('.smart-guide').forEach(function (ln) {
            ln.destroy();
        });
        layer.draw();
    }

    function drawGuideLines(layer, guides) {
        if (!layer) return;
        clearGuideLines(layer);
        if (!guides || !guides.length) return;
        var KonvaRef = global.Konva;
        if (!KonvaRef || !KonvaRef.Line) return;

        guides.forEach(function (g) {
            if (g.kind === 'v') {
                layer.add(
                    new KonvaRef.Line({
                        points: [g.x, g.y1, g.x, g.y2],
                        stroke: '#ec4899',
                        strokeWidth: 1,
                        listening: false,
                        name: 'smart-guide'
                    })
                );
            } else {
                layer.add(
                    new KonvaRef.Line({
                        points: [g.x1, g.y, g.x2, g.y],
                        stroke: '#ec4899',
                        strokeWidth: 1,
                        listening: false,
                        name: 'smart-guide'
                    })
                );
            }
        });
        layer.find('Transformer').forEach(function (t) {
            t.moveToTop();
        });
        layer.draw();
    }

    function createEditorHelpersFallback() {
        return {
            snapDragByGuides: function () {
                return { dx: 0, dy: 0, guides: [] };
            },
            unionClientRect: function () {
                return { x: 0, y: 0, width: 0, height: 0, right: 0, bottom: 0 };
            },
            distributeHorizontal: function () {},
            distributeVertical: function () {}
        };
    }

    async function ensurePdfEditorHelpers(moduleUrl) {
        if (global.__PDF_EDITOR_HELPERS__) return global.__PDF_EDITOR_HELPERS__;
        try {
            global.__PDF_EDITOR_HELPERS__ = await import(moduleUrl);
        } catch (err) {
            console.warn('PDF editor helpers import failed', err);
            global.__PDF_EDITOR_HELPERS__ = createEditorHelpersFallback();
        }
        return global.__PDF_EDITOR_HELPERS__;
    }

    global.PdfLayoutShared = {
        PAGE_SIZE_DIMENSIONS: PAGE_SIZE_DIMENSIONS,
        resolveCurrentPageSize: resolveCurrentPageSize,
        getPageDimensions: getPageDimensions,
        getElementBoundingBox: getElementBoundingBox,
        checkPageBoundaries: checkPageBoundaries,
        checkOverlaps: checkOverlaps,
        snapCoordToGrid: snapCoordToGrid,
        snapPointToGrid: snapPointToGrid,
        keyboardNudgeStep: keyboardNudgeStep,
        isPdfLocked: isPdfLocked,
        isPdfHidden: isPdfHidden,
        clearGuideLines: clearGuideLines,
        drawGuideLines: drawGuideLines,
        createEditorHelpersFallback: createEditorHelpersFallback,
        ensurePdfEditorHelpers: ensurePdfEditorHelpers
    };
})(typeof window !== 'undefined' ? window : globalThis);
