"""Minimal synthetic 835 text for parser tests. Not a sample file."""

from __future__ import annotations


def bpr(amount: str, ymd: str) -> str:
    parts = [
        "BPR", "I", amount, "C", "ACH", "CCP", "01", "999999999", "DA",
        "000111222", "9990000001", "", "01", "999999998", "DA", "000333444", ymd,
    ]
    return "*".join(parts)


def remittance(claim_and_service_segments: list[str], payment: str = "0.00") -> str:
    header = [
        "ISA*00*          *00*          *ZZ*FAKEPAYER      *ZZ*FAKENORTHCLIN  *260301*0800*^*00501*000000901*0*T*:",
        "GS*HP*FAKEPAYER*FAKENORTHCLIN*20260301*0800*901*X*005010X221A1",
        "ST*835*9001",
        bpr(payment, "20260301"),
        "TRN*1*FAKECHECK9001*9990000001",
        "N1*PR*FAKE TEST PLAN*XV*99909",
        "N3*900 SAMPLE STREET",
        "N4*EXAMPLE CITY*TX*00000",
        "N1*PE*FAKE NORTH CLINIC*XX*9990000001",
        "LX*1",
    ]
    body = header + claim_and_service_segments
    count = len(body) - 2 + 1
    body.append(f"SE*{count}*9001")
    body.append("GE*1*901")
    body.append("IEA*1*000000901")
    return "\n".join(segment + "~" for segment in body) + "\n"
