from app.channels.ntv import NtvProgram


def test_ntv_program_to_program_uses_empty_description_when_program_content_is_null():
    # Arrange
    ntv_program = NtvProgram.model_validate(
        {
            "actual_datetime": {
                "broadcast_date": "20261210",
                "start_time": "0129",
                "end_time": "0135",
            },
            "start_time": "2529",
            "end_time": "2535",
            "program_title_excluding_hanrei": "ガイド",
            "program_content": None,
        }
    )

    # Act
    program = ntv_program.to_program()

    # Assert
    assert program.description == ""
