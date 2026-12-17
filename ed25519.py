"""Ed25519 (RFC 8032) 的最小纯 Python 实现：只服务离线许可证的签名与验签。

- 不加任何第三方依赖（与项目“只用标准库 + Pillow”的原则一致）。
- 私钥只存在于发证方（tools/issue-license.py），客户服务器上只有公钥，只能验签。
- 参考 Bernstein 等人的公开参考实现，速度足够（一次验签约几毫秒到几十毫秒）。
"""
import hashlib
import os

_b = 256
_q = 2 ** 255 - 19
_l = 2 ** 252 + 27742317777372353535851937790883648493


def _H(m):
    return hashlib.sha512(m).digest()


def _expmod(b, e, m):
    result = 1
    b %= m
    while e:
        if e & 1:
            result = result * b % m
        b = b * b % m
        e >>= 1
    return result


def _inv(x):
    return _expmod(x, _q - 2, _q)


_d = -121665 * _inv(121666) % _q
_I = _expmod(2, (_q - 1) // 4, _q)


def _xrecover(y):
    xx = (y * y - 1) * _inv(_d * y * y + 1)
    x = _expmod(xx, (_q + 3) // 8, _q)
    if (x * x - xx) % _q != 0:
        x = (x * _I) % _q
    if x % 2 != 0:
        x = _q - x
    return x


_By = 4 * _inv(5) % _q
_Bx = _xrecover(_By)
_B = [_Bx % _q, _By % _q]


def _edwards(P, Q):
    x1, y1 = P
    x2, y2 = Q
    k = _d * x1 * x2 * y1 * y2
    x3 = (x1 * y2 + x2 * y1) * _inv(1 + k)
    y3 = (y1 * y2 + x1 * x2) * _inv(1 - k)
    return [x3 % _q, y3 % _q]


def _scalarmult(P, e):
    Q = [0, 1]
    while e:
        if e & 1:
            Q = _edwards(Q, P)
        P = _edwards(P, P)
        e >>= 1
    return Q


def _encodepoint(P):
    x, y = P
    bits = [(y >> i) & 1 for i in range(_b - 1)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8)) for i in range(_b // 8))


def _bit(h, i):
    return (h[i // 8] >> (i % 8)) & 1


def _decodeint(s):
    return int.from_bytes(s, "little")


def _decodepoint(s):
    if len(s) != 32:
        raise ValueError("公钥或签名长度不正确")
    y = _decodeint(s) & ((1 << 255) - 1)
    if y >= _q:
        raise ValueError("公钥或签名不是规范编码")
    x = _xrecover(y)
    if x & 1 != _bit(s, 255):
        x = _q - x
    P = [x, y]
    if (-x * x + y * y - 1 - _d * x * x * y * y) % _q != 0:
        raise ValueError("公钥或签名不是曲线上的点")
    return P


def publickey(seed):
    """32 字节种子 -> 32 字节公钥。"""
    if len(seed) != 32:
        raise ValueError("种子必须是 32 字节")
    h = _H(seed)
    a = 2 ** (_b - 2) + sum(2 ** i * _bit(h, i) for i in range(3, _b - 2))
    return _encodepoint(_scalarmult(_B, a))


def sign(message, seed):
    """用 32 字节种子给 message 签名，返回 64 字节签名。"""
    if len(seed) != 32:
        raise ValueError("种子必须是 32 字节")
    h = _H(seed)
    a = 2 ** (_b - 2) + sum(2 ** i * _bit(h, i) for i in range(3, _b - 2))
    pk = _encodepoint(_scalarmult(_B, a))
    r = _decodeint(_H(bytes(h[_b // 8:_b // 4]) + message))
    R = _scalarmult(_B, r)
    S = (r + _decodeint(_H(_encodepoint(R) + pk + message)) * a) % _l
    return _encodepoint(R) + S.to_bytes(32, "little")


def verify(public, message, signature):
    """公钥验签：任何格式问题都返回 False，不抛异常（避免许可证导致进程崩溃）。"""
    try:
        if len(public) != 32 or len(signature) != 64:
            return False
        R = _decodepoint(signature[:32])
        S = _decodeint(signature[32:])
        if S >= _l:  # 拒绝可延展签名
            return False
        A = _decodepoint(public)
        h = _decodeint(_H(signature[:32] + public + message))
        return _edwards(R, _scalarmult(A, h)) == _scalarmult(_B, S)
    except (ValueError, TypeError, OverflowError):
        return False


def create_seed():
    """发证方使用：生成一个新的私钥种子。"""
    return os.urandom(32)
