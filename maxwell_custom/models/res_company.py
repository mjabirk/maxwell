import base64
import io
import mimetypes
import re
from urllib.parse import parse_qs, urlparse

from lxml import html as lxml_html
from markupsafe import Markup
from PIL import Image

from odoo import api, models
from odoo.tools import is_html_empty
from odoo.tools.image import image_data_uri
from odoo.tools.misc import file_open

_WEB_IMAGE_ID_RE = re.compile(r'^/web/image/(\d+)(?:-([a-zA-Z0-9]+))?(?:/[^?#]*)?$')
_WEB_IMAGE_MODEL_RE = re.compile(r'^/web/image/([^/]+)/(\d+)/([^/?#]+)(?:/[^?#]*)?$')
_STATIC_ASSET_RE = re.compile(r'^/([a-zA-Z0-9_]+)/static/(.+)$')
_DATA_WEBP_RE = re.compile(r'^data:image/webp;base64,(.+)$', re.IGNORECASE | re.DOTALL)
_PDF_SAFE_IMAGE_MIMETYPES = frozenset({
    'image/png',
    'image/jpeg',
    'image/jpg',
    'image/gif',
    'image/svg+xml',
})


class ResCompany(models.Model):
    _inherit = 'res.company'

    @staticmethod
    def _safe_read_attachment_raw(att):
        """Safely read (raw_bytes, mimetype) from an ir.attachment (or its original_id), returning (None, None) on missing/corrupt filestore files."""
        if not att or not att.exists():
            return None, None
        candidates = [att]
        if 'original_id' in att._fields and att.original_id and att.original_id.exists():
            candidates.append(att.original_id)
        for cand in candidates:
            try:
                raw = cand.raw
                if not raw:
                    continue
                raw_bytes = raw.content if hasattr(raw, 'content') else bytes(raw)
                if raw_bytes:
                    return bytes(raw_bytes), cand.mimetype
            except Exception:
                continue
        return None, None

    @staticmethod
    def _maxwell_bytes_to_pdf_safe_data_uri(raw_bytes, mimetype=None):
        """Return a data URI guaranteed to render in wkhtmltopdf (converting WebP/unsupported formats to PNG)."""
        if not raw_bytes:
            return ''
        if not isinstance(raw_bytes, (bytes, bytearray)):
            raw_bytes = raw_bytes.content if hasattr(raw_bytes, 'content') else bytes(raw_bytes)
        raw_bytes = bytes(raw_bytes)

        mime_lower = (mimetype or '').split(';', 1)[0].strip().lower()
        is_webp = (
            mime_lower == 'image/webp'
            or (len(raw_bytes) >= 12 and raw_bytes[:4] == b'RIFF' and raw_bytes[8:12] == b'WEBP')
        )
        needs_png_conversion = is_webp or (
            mime_lower.startswith('image/') and mime_lower not in _PDF_SAFE_IMAGE_MIMETYPES
        )
        if needs_png_conversion:
            try:
                with Image.open(io.BytesIO(raw_bytes)) as img:
                    out = io.BytesIO()
                    img.save(out, format='PNG')
                    png_bytes = out.getvalue()
                b64_data = base64.b64encode(png_bytes).decode('ascii')
                return f'data:image/png;base64,{b64_data}'
            except Exception:
                pass

        if mime_lower in _PDF_SAFE_IMAGE_MIMETYPES:
            b64_data = base64.b64encode(raw_bytes).decode('ascii')
            return f'data:{mime_lower};base64,{b64_data}'
        return image_data_uri(raw_bytes)

    @api.model
    def _get_maxwell_static_banner_bytes(self, banner_type='header'):
        filename = 'maxwell_header.jpg' if banner_type == 'header' else 'maxwell_footer.jpg'
        with file_open(f'maxwell_custom/static/src/img/{filename}', 'rb') as f:
            return f.read()

    @api.model
    def _get_maxwell_static_banner_data_uri(self, banner_type='header'):
        b64_data = base64.b64encode(self._get_maxwell_static_banner_bytes(banner_type)).decode('ascii')
        return f'data:image/jpeg;base64,{b64_data}'

    def _get_maxwell_header_logo_data_uri(self):
        self.ensure_one()
        if self.logo:
            try:
                raw_logo = self.logo.content if hasattr(self.logo, 'content') else bytes(self.logo)
                if raw_logo:
                    uri = self._maxwell_bytes_to_pdf_safe_data_uri(
                        raw_logo,
                        mimetype=getattr(self.logo, 'mimetype', None),
                    )
                    if uri:
                        return uri
            except Exception:
                pass
        return self._get_maxwell_static_banner_data_uri('header')

    def _find_attachment_by_checksum_prefix(self, unique):
        """Find a readable image attachment matching a checksum hex prefix."""
        if not unique or len(unique) < 6 or not all(c in '0123456789abcdefABCDEF' for c in unique):
            return self.env['ir.attachment'].sudo(), None, None
        candidates = self.env['ir.attachment'].sudo().search([
            ('checksum', '=like', f'{unique.lower()}%'),
            ('mimetype', 'like', 'image/%'),
        ], order='id desc', limit=10)
        for cand in candidates:
            raw_bytes, mimetype = self._safe_read_attachment_raw(cand)
            if raw_bytes:
                return cand, raw_bytes, mimetype
        return self.env['ir.attachment'].sudo(), None, None

    def _resolve_local_web_image_data_uri(self, src):
        if not src:
            return src
        if src.startswith('data:'):
            webp_match = _DATA_WEBP_RE.match(src.strip())
            if webp_match:
                try:
                    raw_webp = base64.b64decode(webp_match.group(1))
                    return self._maxwell_bytes_to_pdf_safe_data_uri(raw_webp, mimetype='image/webp')
                except Exception:
                    return src
            return src

        parsed = urlparse(src)
        path = parsed.path or ''

        raw_bytes = None
        mimetype = None

        if path.startswith('/web/image'):
            match_att = _WEB_IMAGE_ID_RE.match(path)
            if match_att:
                att_id_str, unique = match_att.groups()
                att = self.env['ir.attachment'].sudo().browse(int(att_id_str))
                raw_bytes, mimetype = self._safe_read_attachment_raw(att)
                if not raw_bytes and unique:
                    _, raw_bytes, mimetype = self._find_attachment_by_checksum_prefix(unique)
            else:
                model_name = None
                rec_id = None
                field_name = None
                match_model = _WEB_IMAGE_MODEL_RE.match(path)
                if match_model:
                    model_name, rec_id_str, field_name = match_model.groups()
                    rec_id = int(rec_id_str)
                else:
                    qs = parse_qs(parsed.query or '')
                    if qs.get('id'):
                        model_name = (qs.get('model') or ['ir.attachment'])[0]
                        try:
                            rec_id = int(qs['id'][0])
                        except ValueError:
                            rec_id = None
                        field_name = (qs.get('field') or ['raw'])[0]

                if model_name == 'ir.attachment' and field_name == 'datas':
                    field_name = 'raw'

                if model_name and rec_id and model_name in self.env and model_name in ('res.company', 'ir.attachment'):
                    try:
                        rec = self.env[model_name].sudo().browse(rec_id)
                        if rec.exists() and field_name in rec._fields:
                            if model_name == 'ir.attachment' and field_name in ('datas', 'raw'):
                                raw_bytes, mimetype = self._safe_read_attachment_raw(rec)
                            else:
                                val = rec[field_name]
                                if val:
                                    if hasattr(val, 'content'):
                                        raw_bytes = val.content
                                        mimetype = getattr(val, 'mimetype', None)
                                    elif isinstance(val, (bytes, bytearray)):
                                        raw_bytes = bytes(val)
                                    else:
                                        raw_bytes = base64.b64decode(val)
                    except Exception:
                        return src
        else:
            match_static = _STATIC_ASSET_RE.match(path)
            if match_static:
                module_name, rel_path = match_static.groups()
                try:
                    with file_open(f'{module_name}/static/{rel_path}', 'rb') as f:
                        raw_bytes = f.read()
                    mimetype = mimetypes.guess_type(rel_path)[0]
                except Exception:
                    return src
            else:
                return src

        if raw_bytes:
            try:
                return self._maxwell_bytes_to_pdf_safe_data_uri(raw_bytes, mimetype=mimetype)
            except Exception:
                return src
        return src

    @api.model
    def _get_maxwell_po_report_meta(self, po):
        company = (po.company_id if po else False) or self.env.company
        picking_type = getattr(po, 'picking_type_id', False)
        shipping_partner = (
            (po.dest_address_id if po else False)
            or (picking_type.warehouse_id.partner_id if picking_type and picking_type.warehouse_id and picking_type.warehouse_id.partner_id else False)
            or company.partner_id
        )
        project = getattr(po, 'project_id', False)
        return {
            'shipping_partner': shipping_partner,
            'project_val': project.display_name if project else '',
        }

    def _get_installed_lang_codes(self):
        try:
            langs = [code for code, _ in self.env['res.lang'].get_installed()]
        except Exception:
            langs = []
        current = self.env.context.get('lang')
        if current and current not in langs:
            langs.append(current)
        return langs or [False]

    def _pin_maxwell_footer_attachments(self):
        """Link attachments referenced in report_footer across all installed languages to res.company so autovacuum won't delete them."""
        Attachment = self.env['ir.attachment'].sudo()
        langs = self._get_installed_lang_codes()
        for company in self:
            att_ids = set()
            for lang in langs:
                footer_val = company.with_context(lang=lang).report_footer if lang else company.report_footer
                if is_html_empty(footer_val):
                    continue
                try:
                    wrapper = lxml_html.fragment_fromstring(
                        f'<div class="maxwell-footer-content">{footer_val}</div>',
                        create_parent=False,
                    )
                except Exception:
                    continue
                for img in wrapper.xpath('.//img'):
                    src = img.get('src') or ''
                    path = urlparse(src).path or ''
                    match_att = _WEB_IMAGE_ID_RE.match(path)
                    if match_att:
                        att_ids.add(int(match_att.group(1)))
                    for attr in ('data-attachment-id', 'data-original-id'):
                        val = (img.get(attr) or '').strip()
                        if val.isdigit():
                            att_ids.add(int(val))
            if not att_ids:
                continue
            for att in Attachment.browse(list(att_ids)).exists():
                if att.res_model in (False, '', 'base.document.layout', 'ir.ui.view') or not att.res_id:
                    att.write({
                        'res_model': 'res.company',
                        'res_id': company.id,
                        'public': True,
                    })

    def _get_or_create_permanent_footer_attachment(self):
        """Return a permanent public ir.attachment holding the bundled maxwell_footer.jpg for this company."""
        self.ensure_one()
        Attachment = self.env['ir.attachment'].sudo()
        existing = Attachment.search([
            ('res_model', '=', 'res.company'),
            ('res_id', '=', self.id),
            ('name', '=', 'maxwell_footer.jpg'),
        ], order='id desc', limit=1)
        if existing:
            raw_bytes, _ = self._safe_read_attachment_raw(existing)
            if raw_bytes:
                if not existing.public:
                    existing.public = True
                return existing
        return Attachment.create({
            'name': 'maxwell_footer.jpg',
            'raw': self._get_maxwell_static_banner_bytes('footer'),
            'mimetype': 'image/jpeg',
            'res_model': 'res.company',
            'res_id': self.id,
            'public': True,
        })

    @api.model
    def _heal_maxwell_report_footers(self):
        """Repair any dangling/deleted footer attachment references in res_company.report_footer across all companies and languages."""
        Attachment = self.env['ir.attachment'].sudo()
        companies = self.sudo().with_context(active_test=False).search([])
        langs = self._get_installed_lang_codes()
        for company in companies:
            company._pin_maxwell_footer_attachments()
            for lang in langs:
                localized = company.with_context(lang=lang) if lang else company
                footer_val = localized.report_footer
                if is_html_empty(footer_val) or '/web/image/' not in footer_val:
                    continue
                try:
                    wrapper = lxml_html.fragment_fromstring(
                        f'<div class="maxwell-footer-content">{footer_val}</div>',
                        create_parent=False,
                    )
                except Exception:
                    continue
                changed = False
                for img in wrapper.xpath('.//img'):
                    src = img.get('src') or ''
                    path = urlparse(src).path or ''
                    match_att = _WEB_IMAGE_ID_RE.match(path)
                    if not match_att:
                        continue
                    att_id_str, unique = match_att.groups()
                    att = Attachment.browse(int(att_id_str))
                    raw_bytes, _ = self._safe_read_attachment_raw(att)
                    if raw_bytes:
                        # Ensure valid existing attachment is pinned and drop pending class.
                        if att.res_model in (False, '', 'base.document.layout', 'ir.ui.view') or not att.res_id or not att.public:
                            att.write({
                                'res_model': 'res.company',
                                'res_id': company.id,
                                'public': True,
                            })
                        classes = (img.get('class') or '').split()
                        if 'o_attachment_pending_record_id' in classes:
                            classes = [c for c in classes if c != 'o_attachment_pending_record_id']
                            img.set('class', ' '.join(classes))
                            changed = True
                        continue

                    # Dead or unreadable attachment: recover by checksum prefix, else use permanent static banner.
                    healed_att, _, _ = company._find_attachment_by_checksum_prefix(unique)
                    if healed_att:
                        if healed_att.res_model in (False, '', 'base.document.layout', 'ir.ui.view') or not healed_att.res_id or not healed_att.public:
                            healed_att.write({
                                'res_model': 'res.company',
                                'res_id': company.id,
                                'public': True,
                            })
                    else:
                        healed_att = company._get_or_create_permanent_footer_attachment()

                    short_sum = (healed_att.checksum or '0')[:8]
                    img.set('src', f'/web/image/{healed_att.id}-{short_sum}/{healed_att.name}')
                    img.set('data-attachment-id', str(healed_att.id))
                    classes = [c for c in (img.get('class') or '').split() if c != 'o_attachment_pending_record_id']
                    if classes:
                        img.set('class', ' '.join(classes))
                    elif 'class' in img.attrib:
                        del img.attrib['class']
                    changed = True

                if changed:
                    rebuilt = (wrapper.text or '') + ''.join(
                        lxml_html.tostring(child, encoding='unicode') for child in wrapper
                    )
                    localized.write({'report_footer': rebuilt})

    def write(self, vals):
        res = super().write(vals)
        if 'report_footer' in vals:
            self._pin_maxwell_footer_attachments()
        return res

    def _get_maxwell_footer_html(self):
        self.ensure_one()
        footer_html = self.report_footer
        if is_html_empty(footer_html):
            uri = self._get_maxwell_static_banner_data_uri('footer')
            return Markup(
                f'<img src="{uri}" class="maxwell-footer-img" alt="Maxwell Footer"/>'
            )

        try:
            wrapper = lxml_html.fragment_fromstring(
                f'<div class="maxwell-footer-content">{footer_html}</div>',
                create_parent=False,
            )
        except Exception:
            uri = self._get_maxwell_static_banner_data_uri('footer')
            return Markup(
                f'<img src="{uri}" class="maxwell-footer-img" alt="Maxwell Footer"/>'
            )

        for img in wrapper.xpath('.//img'):
            raw_src = img.get('src') or ''
            resolved = self._resolve_local_web_image_data_uri(raw_src) if raw_src else ''
            for attr in ('data-original-id', 'data-attachment-id'):
                if resolved and resolved.startswith('data:'):
                    break
                attr_val = (img.get(attr) or '').strip()
                if attr_val.isdigit():
                    fallback = self._resolve_local_web_image_data_uri(f'/web/image/{attr_val}')
                    if fallback and fallback.startswith('data:'):
                        resolved = fallback
            if (not resolved) or (
                not resolved.startswith('data:')
                and (urlparse(resolved).path or '').startswith('/web/image')
            ):
                resolved = self._get_maxwell_static_banner_data_uri('footer')
            img.set('src', resolved)
            img.attrib.pop('width', None)
            img.attrib.pop('height', None)
            classes = (img.get('class') or '').split()
            if 'maxwell-footer-img' not in classes:
                classes.append('maxwell-footer-img')
                img.set('class', ' '.join(classes))
        rendered = (wrapper.text or '') + ''.join(
            lxml_html.tostring(child, encoding='unicode') for child in wrapper
        )
        return Markup(rendered)


class BaseDocumentLayout(models.TransientModel):
    _inherit = 'base.document.layout'

    def document_layout_save(self):
        res = super().document_layout_save()
        if self.company_id:
            self.company_id.sudo()._pin_maxwell_footer_attachments()
        return res


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    @api.model
    def _bind_maxwell_optional_paperformats(self):
        for xmlid in (
            'maxwell_custom.purchase_order_form_maxwell_inherit',
            'maxwell_custom.view_move_form_maxwell_inherit',
        ):
            legacy_view = self.env.ref(xmlid, raise_if_not_found=False)
            if legacy_view:
                legacy_view.unlink()
        paperformat = self.env.ref('maxwell_custom.paperformat_maxwell', raise_if_not_found=False)
        if not paperformat:
            return
        optional_xmlids = (
            'sale_pdf_quote_builder.action_report_saleorder_raw',
            'account_edi_ubl_cii.action_report_account_invoices_generated_by_odoo',
        )
        for xmlid in optional_xmlids:
            report = self.env.ref(xmlid, raise_if_not_found=False)
            if report and report.paperformat_id != paperformat:
                report.paperformat_id = paperformat
