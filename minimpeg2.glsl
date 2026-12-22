// ── MINI-MPEG 2, THE PLAYER ── the same for every clip.
//
// The first picture is drawn whole. Then every fourth one is made from the one four before it, and the three between are made from both sides:
// first the middle one, then the two others. So the pictures come in another order than they are shown, and some must be kept: each has a SLOT here.
// Brightness at full size + two colours at half size, in blocks of 16 x 16 pixels. A block
//   stays as it was (made of both sides: their mean)  |  goes along with the block before it  |
//   is shifted by its own way, or its four quarters by theirs, from the picture before, the one after or both, then corrected  |  is drawn new.
// A tile = 8 x 8: 4 of the brightness, 1 of each colour. Its waves are cosines in zigzag order: is there one? how strong? + or -? was it the last?
// A correction may be cut into four tiles of 4 x 4 instead: a wave of each in turn.
// All of it is yes / no questions, each with its own chance of a yes (measured on this clip): arithmetic codes, less than a bit for what is likely.
// A few blocks form a group that starts afresh, so no pixel reads more than about 200 bytes.
//
// This buffer: the slots, 4 x 2 pixels in a texel (two of 12 bits in each number), the top row first; the brightness, above it the two colours.
// Above the slots 4 texels:  which picture is next, its step (0 = decode, 1 = smooth its tile edges), where it starts, which clip  |
// which one is shown, since when, the time now  |  which picture is in slot 0 ... 7.
// iChannel0 ... = the data, iChannel3 = this buffer itself.

// where each question's chances begin
const int MPG_SKIP = 1, MPG_STAY = 13, MPG_FRESH = 19, MPG_SPLIT = 25, MPG_SIDE = 31, MPG_WAY = 49, MPG_HAS = 65, MPG_MEAN = 89, MPG_LEVEL = 105, MPG_WAVE = 249, MPG_LAST = 585, MPG_SMALL = 753;

// the zigzag order, a byte a wave: across | down << 3
const ivec4 MPG_ZIGZAG[4] = ivec4[](
ivec4(67600,151126794,286793753,302711813),ivec4(202578465,674244898,454298886,118363420),ivec4(589967672,959589156,487984919,505752627),ivec4(976958509,639575854,893140278,792149567));

// the quant table of the blocks drawn new, a byte a diagonal (across + down, 0 ... 14): the brightness, the colours. Corrections have none: all waves alike
const ivec4 MPG_QUANT[2] = ivec4[](
ivec4(269619472,337256739,623323692,774910514),
ivec4(269357333,404496675,623323435,758067762));

// the waves of a tile: 8 numbers each, slow ones first (a table: cos() is a little different on every graphics card)
const vec4 MPG_COSINE4[4] = vec4[](vec4(.500000000, .500000000, .500000000, .500000000), vec4(.653281482, .270598050, -.270598050, -.653281482), vec4(.500000000, -.500000000, -.500000000, .500000000), vec4(.270598050, -.653281482, .653281482, -.270598050));   // (a tile of 4 x 4)
const ivec4 MPG_ZIGZAG4 = ivec4(67600, 151126794, 286791954, 185801243);
const vec4 MPG_COSINE[16] = vec4[](
vec4(.353553391, .353553391, .353553391, .353553391), vec4(.353553391, .353553391, .353553391, .353553391),
vec4(.490392640, .415734806, .277785117, .097545161), vec4(-.097545161, -.277785117, -.415734806, -.490392640),
vec4(.461939766, .191341716, -.191341716, -.461939766), vec4(-.461939766, -.191341716, .191341716, .461939766),
vec4(.415734806, -.097545161, -.490392640, -.277785117), vec4(.277785117, .490392640, .097545161, -.415734806),
vec4(.353553391, -.353553391, -.353553391, .353553391), vec4(.353553391, -.353553391, -.353553391, .353553391),
vec4(.277785117, -.490392640, .097545161, .415734806), vec4(-.415734806, -.097545161, .490392640, -.277785117),
vec4(.191341716, -.461939766, .461939766, -.191341716), vec4(-.191341716, .461939766, -.461939766, .191341716),
vec4(.097545161, -.277785117, .415734806, -.490392640), vec4(.490392640, -.415734806, .277785117, -.097545161));

int mpgByte(int at)
{
    int i = at/3, s = 16 - 8*(at % 3);                                                 // 24 bits in a number
// (the data tabs)
    return 0;
}

// ── the arithmetic decoder ──
int mpgAt;
uint mpgRange, mpgCode;

void mpgOpen(int at)
{
    mpgRange = 0xffffffffu;
    mpgCode = uint(mpgByte(at)) << 24 | uint(mpgByte(at + 1) << 16 | mpgByte(at + 2) << 8 | mpgByte(at + 3));
    mpgAt = at + 4;
}

int mpgAsk(int question)                                                               // yes = 1
{
    uint yes = (mpgRange >> 8)*uint(mpgByte(question)) + (mpgRange >> 9);
    int r = int(mpgCode < yes);
    if (r == 1) mpgRange = yes;
    else { mpgCode -= yes;  mpgRange -= yes; }
    for (int i = 0; i < 2; i++) if (mpgRange < 16777216u) { mpgRange <<= 8;  mpgCode = mpgCode << 8 | uint(mpgByte(mpgAt++)); }
    return r;
}

int mpgNumber(int q)                                                                   // 0, 1, 2 ...: how many bits n + 1 has, then those bits
{
    int bits = 0, u = 1;
    for (int i = min(iFrame, 0); i < 15; i++) { if (mpgAsk(q + min(bits, 5)) == 0) break;  bits++; }
    for (int i = min(iFrame, 0); i < bits; i++) { int b = mpgAsk(i == 0 ? q + (bits > 1 ? 7 : 6) : 0);  u = u << 1 | b; }
    return u - 1;
}

int mpgSigned(int q)
{
    int v = mpgNumber(q);
    if (v != 0) if (mpgAsk(0) == 1) v = -v;
    return v;
}

// ── the slots ── plane 0 = the brightness, 1 and 2 = the colours
ivec2 mpgCorner(int slot, int plane) { return ivec2(slot % MPG_GRID.x, slot/MPG_GRID.x)*MPG_SLOT + (plane == 0 ? ivec2(0) : ivec2((plane - 1)*MPG_SIZE.x/8, MPG_SIZE.y/2)); }

float mpgPixel(int slot, int plane, ivec2 p)
{
    p = clamp(p, ivec2(0), (plane == 0 ? MPG_SIZE : MPG_SIZE/2) - 1);
    int v = int(texelFetch(iChannel3, mpgCorner(slot, plane) + ivec2(p.x >> 2, p.y >> 1), 0)[p.x & 3]);
    return float((p.y & 1) == 0 ? v & 4095 : v >> 12)/1024. - 2.;
}

vec4 mpgPack(mat2x4 c)
{
    ivec4 a = clamp(ivec4(floor(c[0]*1024. + .5)) + 2048, 0, 4095), b = clamp(ivec4(floor(c[1]*1024. + .5)) + 2048, 0, 4095);
    return vec4(a | b << 12);
}

vec4 mpgCubic(vec4 x) { x = abs(x);  return mix(mix(vec4(0.), ((2.5 - .5*x)*x - 4.)*x + 2., vec4(lessThan(x, vec4(2.)))), (1.5*x - 2.5)*x*x + 1., vec4(lessThan(x, vec4(1.)))); }

// a texel's 4 x 2 pixels out of a slot, shifted by "way" (quarter pixels; the colours are half size: eighths)
mat2x4 mpgShifted(int slot, int plane, ivec2 p, ivec2 way)
{
    int d = plane == 0 ? 2 : 3;
    vec2 f = vec2(way & ((1 << d) - 1))/float(1 << d);
    mat2x4 c = mat2x4(0.);
    p += way >> d;
    for (int y = -1; y < 4; y++)
    {
        vec4 v = mpgCubic(float(y) - f.y - vec4(0., 1., 0., 1.));
        if (v.xy == vec2(0.)) continue;
        for (int x = -1; x < 6; x++)
        {
            vec4 w = mpgCubic(float(x) - f.x - vec4(0., 1., 2., 3.));
            if (w == vec4(0.)) continue;
            w *= mpgPixel(slot, plane, p + ivec2(x, y));
            c[0] += v.x*w;  c[1] += v.y*w;
        }
    }
    return c;
}

// what kind of picture starts at a byte of the data:  x = its slot, y and z = the slots it is made from (15 = none), w = which layer it is in
// more:  x = what a block that stays is made from (0 = the first, 2 = both), y = which step, z = blocks in a group, w = shown so much later than its turn
ivec4 mpgKind(int at, out ivec4 more)
{
    int t = MPG_KINDS + 4*mpgByte(at), a = mpgByte(t), b = mpgByte(t + 1), c = mpgByte(t + 2);
    more = ivec4(b >> 6, c & 15, 1 << (c >> 4), mpgByte(t + 3) - 128);
    return ivec4(a & 15, a >> 4, b & 15, (b >> 4) & 3);
}

int mpgLong(int at, int i) { at += 1 + i*MPG_WIDE;  return MPG_WIDE == 1 ? mpgByte(at) : mpgByte(at) << 8 | mpgByte(at + 1); }   // how long group i is

int mpgSkipped(int at, int groups, int all)                                            // where group "groups" of "all" starts
{
    int a = at + 1 + all*MPG_WIDE;
    for (int i = min(iFrame, 0); i < groups; i++) a += mpgLong(at, i);
    return a;
}

// adds wave k of a tile to a texel's pixels (p = where they are in the tile)
void mpgAdd(inout mat2x4 s, int level, int k, int colour, bool fresh, bool little, ivec2 p)
{
    if (little)
    {
        if ((k & 3) != (p.x >> 2) + 2*(p.y >> 2)) return;                              // another quarter's
        k >>= 2;
        int z = (MPG_ZIGZAG4[k >> 2] >> (24 - 8*(k & 3))) & 255;
        vec4 a = float(level)*MPG_COSINE4[z & 7], c = MPG_COSINE4[z >> 3];
        s[0] += c[p.y & 3]*a;  s[1] += c[(p.y & 3) + 1]*a;
        return;
    }
    int z = (MPG_ZIGZAG[k >> 4][(k >> 2) & 3] >> (24 - 8*(k & 3))) & 255, across = z & 7, down = z >> 3, d = across + down;
    vec4 a = float(level)*(fresh ? float((MPG_QUANT[colour][d >> 2] >> (24 - 8*(d & 3))) & 255)/16. : 1.)*MPG_COSINE[2*across + (p.x >> 2)], c = MPG_COSINE[2*down + (p.y >> 2)];
    s[0] += c[p.y & 3]*a;  s[1] += c[(p.y & 3) + 1]*a;
}

// ── a texel of the picture that starts at byte "at" ── p = its top left pixel in the plane
mat2x4 mpgDecode(int at, int plane, ivec2 p)
{
    ivec4 more, kind = mpgKind(at, more);
    int layer = kind.w, all = (MPG_SIZE.x >> 4)*(MPG_SIZE.y >> 4), group = more.z;
    ivec2 b = plane == 0 ? p >> 4 : p >> 3;
    int m = b.x + b.y*(MPG_SIZE.x >> 4);                                               // its block
    int quarter = plane == 0 ? ((p.x >> 3) & 1) + 2*((p.y >> 3) & 1) : ((p.x >> 2) & 1) + 2*((p.y >> 2) & 1), mine = plane == 0 ? quarter : 3 + plane;   // its quarter, its tile
    mpgOpen(mpgSkipped(at, m/group, (all + group - 1)/group));

    int from = more.x, skipped = 1, earlier = 1, stayed = 0, wasFresh = 0, wasSplit = 0, myFrom = 0;   // from: 0 = the first side, 1 = the second, 2 = both
    ivec4 way = ivec4(0), myWay = ivec4(0);                                            // xy = in the first, zw = in the second
    ivec3 mean = ivec3(0);
    bool fresh = false;
    mat2x4 s = mat2x4(0.);
    for (int i = m - m % group + min(iFrame, 0); i <= m; i++)
    {
        bool skip = false;
        fresh = kind.y == 15;
        if (!fresh) skip = mpgAsk(MPG_SKIP + 4*layer + 2*earlier + skipped) == 1;
        earlier = skipped;  skipped = int(skip);
        if (skip)
        {
            bool stay = from == more.x && way.xy == ivec2(0) && (more.x != 2 || way.zw == ivec2(0));
            if (!stay) stay = mpgAsk(MPG_STAY + 2*layer + stayed) == 1;
            if (stay) { from = more.x;  way = ivec4(0); }
            stayed = int(stay);  wasFresh = 0;  wasSplit = 0;  myFrom = from;  myWay = way;
            continue;
        }
        stayed = 0;
        if (!fresh) fresh = mpgAsk(MPG_FRESH + 2*layer + wasFresh) == 1;
        wasFresh = int(fresh);
        int parts = 0;
        if (!fresh) parts = mpgAsk(MPG_SPLIT + 2*layer + wasSplit) == 1 ? 4 : 1;
        wasSplit = int(parts == 4);
        for (int j = 0; j < parts; j++)
        {
            if (kind.z != 15)
            {
                int q = MPG_SIDE + 6*layer + 2*from;
                from = layer > 0 ? 2*mpgAsk(q) : 0;
                if (from != 2) from = mpgAsk(q + 1);
            }
            ivec2 step = ivec2(0);
            if (from != 1) { step.x = mpgSigned(MPG_WAY);  step.y = mpgSigned(MPG_WAY + 8);  way.xy += step; }
            if (from != 0)
            {
                if (from == 2) way.zw -= step;                                         // both: likely the mirrored way
                step.x = mpgSigned(MPG_WAY);  step.y = mpgSigned(MPG_WAY + 8);  way.zw += step;
            }
            if (j == 0 || j == quarter) { myFrom = from;  myWay = way; }
        }
        int has = 0, n = 0, q = MPG_HAS + (fresh ? 18 : 6*layer);
        for (int t = 0; t < 6; t++)                                                    // which tiles have waves
        {
            if (t == 4) { n = 0;  q += 3; }
            int one = mpgAsk(q + min(n, 2));
            n += one;  has |= one << t;
        }
        for (int t = 0; t < 6; t++)
        {
            bool here = i == m && t == mine;
            int colour = int(t > 3), type = colour + (fresh ? 2 : 0), before = 0;
            if (fresh)                                                                 // its mean: the step from the one before
            {
                int c = max(0, t - 3), v = mean[c] + mpgSigned(MPG_MEAN + 8*colour);
                mean[c] = v;
                if (here) mpgAdd(s, v, 0, colour, true, false, p & 7);
            }
            if (((has >> t) & 1) == 0) { if (here) break;  continue; }
            bool little = false;
            if (!fresh) little = mpgAsk(MPG_SMALL + colour) == 1;
            if (little) type += 4;
            for (int k = int(fresh) + min(iFrame, 0); k < 64; k++)
            {
                int w = k < 16 ? k : 12 + k/4;
                if (mpgAsk(MPG_WAVE + 56*type + 28*before + w) == 0) { before = 0;  continue; }
                int level = 1 + mpgNumber(MPG_LEVEL + 8*(3*type + (k < 2 ? 0 : k < 10 ? 1 : 2)));
                if (mpgAsk(0) == 1) level = -level;
                if (here) mpgAdd(s, level, k, colour, fresh, little, p & 7);
                before = 1;
                if (k < 63) if (mpgAsk(MPG_LAST + 28*type + w) == 1) break;
            }
            if (here) break;
        }
    }
    s *= MPG_STEPS[more.y][min(plane, 1)];
    if (fresh) return s;
    float share = myFrom == 2 ? .5 : 1.;
    if (myFrom != 1) s += share*mpgShifted(kind.y, plane, p, myWay.xy);
    if (myFrom != 0) s += share*mpgShifted(kind.z, plane, p, myWay.zw);
    return s;
}

// ── the edge between two tiles made smoother, where both sides are smooth ── a, b | c, d
float mpgEdge(float a, float b, float c, float d, float step)
{
    vec2 few = clamp(2. - vec2(abs(c - b), max(abs(a - b), abs(c - d)))/(vec2(1., .2)*step), 0., 1.);
    return few.x*few.y*clamp((4.*(c - b) + a - d)/8., -.2*step, .2*step);
}

float mpgSmooth(int slot, int plane, ivec2 p, float step)
{
    float c = mpgPixel(slot, plane, p), r = c;
    ivec2 S = plane == 0 ? MPG_SIZE : MPG_SIZE/2;
    for (int i = 0; i < 2; i++)
    {
        ivec2 d = ivec2(1 - i, i);
        if ((p[i] & 7) == 7 && p[i] + 1 < S[i]) r += mpgEdge(mpgPixel(slot, plane, p - d), c, mpgPixel(slot, plane, p + d), mpgPixel(slot, plane, p + 2*d), step);
        if ((p[i] & 7) == 0 && p[i] > 0) r -= mpgEdge(mpgPixel(slot, plane, p - 2*d), mpgPixel(slot, plane, p - d), c, mpgPixel(slot, plane, p + d), step);
    }
    return r;
}

void mainImage(out vec4 fragColor, in vec2 fragCoord)
{
    fragColor = vec4(0.);
    ivec2 p = ivec2(fragCoord), home = ivec2(0, MPG_GRID.y*MPG_SLOT.y);
    bool data = iFrame > 0
        && // (all here)
        ;
    if (!data || p.x >= max(4, MPG_GRID.x*MPG_SLOT.x) || p.y > home.y) return;         // (or the data tabs are not unpacked yet)
    vec4 next = texelFetch(iChannel3, home, 0), show = texelFetch(iChannel3, home + ivec2(1, 0), 0), held[2];
    held[0] = texelFetch(iChannel3, home + ivec2(2, 0), 0);
    held[1] = texelFetch(iChannel3, home + ivec2(3, 0), 0);
    if (next.w != MPG_ID || iTime < show.z) { next = vec4(0., 0., MPG_START, MPG_ID);  show = vec4(-1., iTime, iTime, 0.);  held[0] = held[1] = vec4(-1.); }   // from the start

    int turn = int(next.x), at = int(next.z);
    ivec4 more, kind = mpgKind(at, more);
    int slot = kind.x;
    float old = held[slot >> 2][slot & 3];
    bool decode = next.y == 0. && (old < 0. || old < show.x), polish = next.y == 1.;  // a slot is free once its picture was shown

    if (p.y < home.y)
    {
        ivec2 a = p/MPG_SLOT;
        p -= a*MPG_SLOT;
        if (p.x >= MPG_SLOT.x || a.x >= MPG_GRID.x) return;
        int mine = a.x + a.y*MPG_GRID.x, plane = p.y < MPG_SIZE.y/2 ? 0 : p.x < MPG_SIZE.x/8 ? 1 : 2;
        if (mine != slot || !(decode || polish)) { fragColor = texelFetch(iChannel3, ivec2(fragCoord), 0);  return; }
        p -= mpgCorner(0, plane);
        p *= ivec2(4, 2);
        if (decode) { fragColor = mpgPack(mpgDecode(at, plane, p));  return; }
        mat2x4 c;
        float step = MPG_STEPS[more.y][min(plane, 1)];
        for (int i = 0; i < 8; i++) c[i >> 2][i & 3] = mpgSmooth(slot, plane, p + ivec2(i & 3, i >> 2), step);
        fragColor = mpgPack(c);
        return;
    }
    if (p.x > 3) return;
    if (decode) next.y = 1.;
    else if (polish)
    {
        int all = ((MPG_SIZE.x >> 4)*(MPG_SIZE.y >> 4) + more.z - 1)/more.z;
        held[slot >> 2][slot & 3] = float(turn + more.w);
        next = vec4(turn + 1, 0., (turn + 1) % MPG_COUNT == 0 ? MPG_START : float(mpgSkipped(at, all, all)), MPG_ID);
    }
    bool ready = false;                                                                // is the next one to show there?
    for (int i = 0; i < 8; i++) if (held[i >> 2][i & 3] == show.x + 1.) ready = true;
    if (ready && show.x < 0.) show.xy = vec2(0., iTime + .1);
    else if (ready && iTime >= show.y + 1./MPG_FPS) show.xy = vec2(show.x + 1., max(show.y + 1./MPG_FPS, iTime - 1./MPG_FPS));   // a slow computer plays slower, it skips nothing
    show.z = iTime;
    fragColor = p.x == 0 ? next : p.x == 1 ? show : held[p.x - 2];
}
// ── THE IMAGE TAB ──

float pixel(int slot, int plane, ivec2 p)                                              // plane 0 = the brightness, 1 and 2 = the colours; from the top left
{
    p = clamp(p, ivec2(0), (plane == 0 ? MPG_SIZE : MPG_SIZE/2) - 1);
    ivec2 a = ivec2(slot % MPG_GRID.x, slot/MPG_GRID.x)*MPG_SLOT + (plane == 0 ? ivec2(0) : ivec2((plane - 1)*MPG_SIZE.x/8, MPG_SIZE.y/2));
    int v = int(texelFetch(iChannel0, a + ivec2(p.x >> 2, p.y >> 1), 0)[p.x & 3]);
    return float((p.y & 1) == 0 ? v & 4095 : v >> 12)/1024. - 2.;
}

float sharp(float x) { x = abs(x);  return x < 1. ? (1.5*x - 2.5)*x*x + 1. : x < 2. ? ((2.5 - .5*x)*x - 4.)*x + 2. : 0.; }   // (Catmull-Rom)

void mainImage(out vec4 fragColor, in vec2 fragCoord)
{
    vec2 S = vec2(MPG_SIZE);
    float zoom = min(iResolution.x/S.x, iResolution.y/S.y);                            // canvas pixels per picture pixel
    vec2 u = .5*S + (fragCoord - .5*iResolution.xy)/zoom;  u.y = S.y - u.y;             // the place in the picture, from its top left
    vec2 e = clamp((.5*S - abs(u - .5*S))*zoom + .5, 0., 1.);                          // 0 outside it
    fragColor = vec4(0., 0., 0., 1.);
    ivec2 home = ivec2(0, MPG_GRID.y*MPG_SLOT.y);
    float now = texelFetch(iChannel0, home + ivec2(1, 0), 0).x;
    int slot = -1;
    for (int i = 0; i < 8; i++) if (texelFetch(iChannel0, home + ivec2(2 + (i >> 2), 0), 0)[i & 3] == now) slot = i;
    if (e.x*e.y == 0. || now < 0. || slot < 0) return;
    float r = max(1., 1./zoom), sum = 0., light = 0.;                                  // shown smaller: the filter reaches further
    ivec2 a = ivec2(ceil(u - 2.*r - .5)), b = ivec2(floor(u + 2.*r - .5));
    for (int y = a.y; y <= b.y; y++)
    for (int x = a.x; x <= b.x; x++)
    {
        vec2 d = (vec2(x, y) + .5 - u)/r;
        float w = sharp(d.x)*sharp(d.y);
        light += w*pixel(slot, 0, ivec2(x, y));  sum += w;
    }
    vec2 h = .5*u - .5, f = fract(h), c = vec2(0.);                                    // the colours: a mix of the four around it
    for (int i = 0; i < 4; i++)
    {
        ivec2 o = ivec2(i & 1, i >> 1), q = ivec2(floor(h)) + o;
        vec2 w = mix(1. - f, f, vec2(o));
        c += w.x*w.y*vec2(pixel(slot, 1, q), pixel(slot, 2, q));
    }
    fragColor.rgb = clamp(MPG_MID + light/sum*MPG_LIGHT + c.x*MPG_COL1 + c.y*MPG_COL2, 0., 1.)*e.x*e.y;
}
