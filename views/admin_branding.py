"""Admin settings > Branding (superadmin only): company name and logo."""

from __future__ import annotations

import streamlit as st

from services import branding_service as bs


def render(user) -> None:
    current = bs.get_branding()
    st.caption("Shown in the navigation panel and on the sign-in page. Changes apply to all users.")
    left, right = st.columns([1.4, 1], gap="large")
    with left:
        name = st.text_input("Company name", value=current.name, max_chars=bs.MAX_NAME, key="brand_name")
        upload = st.file_uploader(
            "Logo (PNG, JPEG or WebP, up to 256 KB)",
            type=["png", "jpg", "jpeg", "webp"],
            key="brand_logo_file",
        )
        c1, c2 = st.columns(2)
        if c1.button(" ", icon=":material/save:", help="Save branding", type="primary", key="brand_save"):
            try:
                data = upload.getvalue() if upload is not None else None
                mime = None
                if upload is not None:
                    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}.get(
                        (upload.name or "").rsplit(".", 1)[-1].lower()
                    )
                bs.save_branding(user.id, user.role, name=name, logo=data, logo_mime=mime)
                st.toast("Branding saved")
                st.rerun()
            except bs.BrandingError as exc:
                st.error(exc.args[0] if exc.args else "Branding could not be saved.")
        if current.logo_uri and c2.button(" ", icon=":material/delete:", help="Remove logo", key="brand_remove"):
            bs.save_branding(user.id, user.role, name=name, remove_logo=True)
            st.toast("Logo removed")
            st.rerun()
    with right:
        st.markdown("**Preview**")
        if current.logo_uri:
            st.markdown(f'<img src="{current.logo_uri}" alt="Company logo" style="height:44px"/>', unsafe_allow_html=True)
        st.markdown(f"**{current.name}**")
