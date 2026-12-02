import privacy
import tracing


def test_langfuse_mask_hides_every_email():
    data = {"customer_email": "a@b.test", "x": ["hi a.b+c@d.co.test", {"k@k.test": ("z@z.test",)}]}
    assert "@" not in str(tracing._mask(data=data)) and privacy.MASK in str(tracing._mask(data=data))
