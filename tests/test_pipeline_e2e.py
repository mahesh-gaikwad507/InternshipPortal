"""End-to-end integration tests covering batch fault isolation and approval workflow."""

from __future__ import annotations

from pathlib import Path

from document_processor import DocumentProcessor
from excel_exporter import read_excel_dataframe
from storage import RecordStorage


def test_e2e_batch_with_corrupt_and_valid_documents(
    tmp_path: Path,
    complete_digital_pdf: bytes,
    offer_png_sample: bytes,
):
    storage = RecordStorage(extracted_data_dir=tmp_path / "extracted_data")
    excel_path = tmp_path / "output" / "Internship_Records.xlsx"
    processor = DocumentProcessor(
        storage=storage,
        excel_path=excel_path,
        upload_dir=tmp_path / "uploads",
    )

    batch = [
        ("corrupt.pdf", b"not-a-valid-pdf"),
        ("empty.png", b""),
        ("priya_offer.pdf", complete_digital_pdf),
        ("priya_photo.png", offer_png_sample),
    ]
    outcomes = processor.process_batch(batch)
    assert len(outcomes) == 4
    assert outcomes[0].success is False
    assert outcomes[1].success is False
    assert outcomes[2].success is True
    assert outcomes[3].success is True

    # Pending review before approval -> Excel should NOT contain unapproved records
    assert len(storage.list_approved_records()) == 0
    assert not excel_path.exists()

    # Approve first valid record -> writes JSON and Excel
    rec_pdf = outcomes[2].record
    assert rec_pdf is not None
    approved, json_path, out_excel, written = processor.approve_and_save_record(rec_pdf.record_id)
    assert approved.review_status == "Approved"
    assert json_path.exists()
    assert out_excel.exists()
    assert written is True

    # Reject second valid record -> never added to Excel
    rec_png = outcomes[3].record
    assert rec_png is not None
    # Note: rec_png should have detected a potential duplicate against rec_pdf!
    assert rec_png.duplicate_info.is_potential_record_duplicate is True
    rejected = processor.reject_record(rec_png.record_id)
    assert rejected.review_status == "Rejected"

    df = read_excel_dataframe(excel_path)
    assert len(df) == 1
    assert df.iloc[0]["Source Document"] == "priya_offer.pdf"

    counts = storage.get_dashboard_counts()
    assert counts["approved"] == 1
    assert counts["rejected"] == 1
    assert counts["failed"] == 2

    # Verify stored upload deletion & complete record deletion
    stored_uploads = processor.list_stored_uploads()
    assert len(stored_uploads) == 2

    # Delete raw uploaded file for rejected record only
    assert processor.delete_uploaded_file_by_path(stored_uploads[0]["path"]) is True
    assert len(processor.list_stored_uploads()) == 1

    # Delete approved record completely -> removes upload, JSON, queue entry, and Excel row
    del_res = processor.delete_record_completely(rec_pdf.record_id, remove_from_excel=True)
    assert del_res["deleted"] is True
    assert del_res["excel_removed"] is True
    assert len(processor.list_stored_uploads()) == 0
    assert storage.get_record(rec_pdf.record_id) is None
    df_after = read_excel_dataframe(excel_path)
    assert len(df_after) == 0
