"""PDFium adapter for Docling's OCR queries on nested PDF Form XObjects.

Docling 2.158 uses object bounds without applying parent Form transformations.
Keep its parsing and hybrid OCR logic, but put these bounds in page coordinates.
This overrides a private backend hook; recheck it when upgrading Docling.
"""

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from docling.backend.pypdfium2_backend import (
    PyPdfiumDocumentBackend,
    PyPdfiumPageBackend,
    _rect_to_display_frame,
)
from docling.utils.locks import pypdfium2_lock
from docling_core.types.doc import BoundingBox, CoordOrigin


def _page_bounds(obj):
    """Apply ancestor Form matrices; the object's own matrix is already included."""
    bounds = obj.get_bounds()
    matrix = pdfium.PdfMatrix()
    parent = obj.container
    while parent is not None:
        matrix = matrix.multiply(parent.get_matrix())
        parent = parent.container
    return matrix.on_rect(*bounds)


class FormAwarePdfiumPageBackend(PyPdfiumPageBackend):
    """Locate nested text, images and paths in the page coordinate system."""

    def _get_object_bucket(self, obj_type):
        bucket = self._object_index.get(obj_type)
        if bucket is not None:
            return bucket

        # get_size takes the same non-reentrant PDFium lock.
        page_size = self.get_size()
        with pypdfium2_lock:
            bucket = self._object_index.get(obj_type)
            if bucket is not None:
                return bucket

            page = self._require_page()
            rotation = page.get_rotation()
            origin = page.get_bbox()[:2]
            bucket = []
            for obj in page.get_objects(filter=[obj_type]):
                invisible = (
                    obj_type == pdfium_c.FPDF_PAGEOBJ_TEXT
                    and pdfium_c.FPDFTextObj_GetTextRenderMode(obj.raw) in (3, 7)
                )
                bounds = _rect_to_display_frame(_page_bounds(obj), rotation, page_size, origin)
                bbox = BoundingBox.from_tuple(
                    bounds, origin=CoordOrigin.BOTTOMLEFT
                ).to_top_left_origin(page_height=page_size.height)
                bucket.append((bbox, invisible))

            self._object_index[obj_type] = bucket
            return bucket

    def get_embedded_image(self, bbox, *, overlap_threshold=0.8):
        # The upstream direct-image shortcut also uses untransformed object bounds.
        # On Form pages, let OCR use its normal rendered crop instead.
        if self._get_object_bucket(pdfium_c.FPDF_PAGEOBJ_FORM):
            return None
        return super().get_embedded_image(bbox, overlap_threshold=overlap_threshold)


class FormAwarePdfiumDocumentBackend(PyPdfiumDocumentBackend):
    """Use corrected geometry for each page without modifying Docling itself."""

    def load_page(self, page_no):
        with pypdfium2_lock:
            return FormAwarePdfiumPageBackend(self._pdoc, self.document_hash, page_no)
