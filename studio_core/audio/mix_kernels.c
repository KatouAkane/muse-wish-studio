/* MuseWish Studio, MIT. Optional vector primitives for the local Python renderer.
 * Stereo doubles. No approximate math, reassociation or fused multiply-add.
 * Every lane sums tracks and FIR taps in the original order. */
#include <immintrin.h>
#include <stddef.h>
#define EXPORT __declspec(dllexport)
#pragma fp_contract(off)

EXPORT void mix_width(double *x, int n, double pole, double width, double *blocks, int step) {
    double state = 0.0;
    for(int b=0; b<n; b+=step) {
        int end = b+step < n ? b+step : n;
        double peak = 0;
        for(int i=b;i<end;i++) {
            double l=x[2*i],r=x[2*i+1], mid=(l+r)*.5, side=(l-r)*.5;
            if(mid<0) mid=-mid;
            if(mid>peak) peak=mid;
            double low = (1-pole)*side+state;
            state = pole*low;
            double delta = (width-1)*side-width*low;
            x[2*i]=l+delta;
            x[2*i+1]=r-delta;
        }
        blocks[b/step]=peak;
    }
}

EXPORT void mix_glue(double *x, int n, const double *gain, int step) {
    for(int b=0; b<n; b+=step) {
        int end=b+step<n ? b+step : n;
        int k=b/step;
        double slope=(gain[k+1]-gain[k])/step;
        for(int i=b;i<end;i++) {
            double g=gain[k]+slope*(i-b);
            x[2*i]*=g;
            x[2*i+1]*=g;
        }
    }
}

/* Gains are sampled at each control point and every 32 frames during pans.
 * The last marker is one past the end. Source can alias destination. */
EXPORT void mix_fader(const double *src, double *dst, const int *at, const double *lr, int count) {
    for(int j=0;j+1<count;j++) {
        int start=at[j], end=at[j+1];
        double l=lr[2*j], r=lr[2*j+1];
        double dl=(lr[2*j+2]-l)/(end-start), dr=(lr[2*j+3]-r)/(end-start);
        if(src==dst && l==1 && r==1 && dl==0 && dr==0) continue;
        for(int i=start;i<end;i++) {
            dst[2*i]=src[2*i]*(l+dl*(i-start));
            dst[2*i+1]=src[2*i+1]*(r+dr*(i-start));
        }
    }
}

EXPORT void mix_bus(const double *const *src, const double *lr, int tracks,
                    double *out, int n) {
    /* src[0] is the stereo ambience bed. n counts doubles, not frames. */
    for (int b = 0; b < n; b += 2048) {
        const int stop = (n - b > 2048) ? b + 2048 : n;
        for (int i = b; i < stop; ++i) out[i] = src[0][i];
        for (int t = 0; t < tracks; ++t) {
            const double *channel = src[t + 1];
            const double l = lr[2*t], r = lr[2*t+1];
            const __m256d g = _mm256_setr_pd(l,r,l,r);
            const __m256i magnitude = _mm256_set1_epi64x(0x7fffffffffffffffLL);
            const __m256i tiny = _mm256_set1_epi64x(63LL << 52);
            const __m256i loud = _mm256_set1_epi64x(143LL << 52);
            const int bounded = (l >= -65536 && l <= 65536 && r >= -65536 && r <= 65536);
            int i = b;
            for (; i + 4 <= stop; i += 4) {
                const __m256d acc = _mm256_loadu_pd(out+i);
                const __m256d x = _mm256_loadu_pd(channel+i);
                /* Quiet biquad tails can be subnormal. A term < 2^-960
                 * scaled by <= 2^16 cannot change a double > 2^-880
                 * under round-to-nearest. Preserve tails near silence. */
                __m256i small = _mm256_cmpgt_epi64(tiny,_mm256_and_si256(_mm256_castpd_si256(x),magnitude));
                __m256i big = _mm256_cmpgt_epi64(_mm256_and_si256(_mm256_castpd_si256(acc),magnitude),loud);
                if (bounded && _mm256_movemask_pd(_mm256_castsi256_pd(_mm256_and_si256(small,big))) == 15)
                    continue;
                _mm256_storeu_pd(out+i, _mm256_add_pd(acc, _mm256_mul_pd(x,g)));
            }
            for (; i < stop; ++i) out[i] += channel[i] * lr[2*t+(i&1)];
        }
    }
}

/* Same transposed direct form II recurrence as scipy.signal.sosfilt.
 * L/R are the two lanes of one SSE register. State never resets mid-song. */
EXPORT void mix_sos(const double *src, double *out, int frames,
                    const double *coeff, int sections) {
    for (int s = 0; s < sections; ++s) {
        const double *h = coeff + s*6;
        const __m128d b0 = _mm_set1_pd(h[0]), b1 = _mm_set1_pd(h[1]), b2 = _mm_set1_pd(h[2]);
        const __m128d a1 = _mm_set1_pd(h[4]), a2 = _mm_set1_pd(h[5]);
        __m128d z1 = _mm_setzero_pd(), z2 = _mm_setzero_pd();
        for (int i = 0; i < frames; ++i) {
            const __m128d x = _mm_loadu_pd(src + 2*i);
            const __m128d y = _mm_add_pd(_mm_mul_pd(x,b0),z1);
            z1 = _mm_add_pd(z2,_mm_sub_pd(_mm_mul_pd(x,b1),_mm_mul_pd(y,a1)));
            z2 = _mm_sub_pd(_mm_mul_pd(x,b2),_mm_mul_pd(y,a2));
            _mm_storeu_pd(out + 2*i,y);
        }
        src = out;
    }
}

/* 4x upfirdn for the 81-tap FIR, compensating its 40-sample delay.
 * Input has ten zero frames of padding on each outer edge. For phases 1..3
 * tap zero of the reversed polyphase kernel is zero (81..83 are beyond 80).
 * Eight stereo frames need only the running maxima, no 4x output array. */
EXPORT double mix_peak(const double *padded, int frames, const double *poly) {
    const __m256d sign = _mm256_set1_pd(-0.0);
    __m256d largest = _mm256_setzero_pd();
    int i = 0;
    for (; i+8 <= frames; i+=8) {
        for (int phase = 0; phase < 4; ++phase) {
            const double *h = poly+phase*21;
            __m256d a = _mm256_setzero_pd(), b = a, c = a, d = a;
            for (int k = 0; k < 21; ++k) {
                const __m256d w = _mm256_broadcast_sd(h+k);
                const double *x = padded+2*(i+k);
                a = _mm256_add_pd(a,_mm256_mul_pd(w,_mm256_loadu_pd(x)));
                b = _mm256_add_pd(b,_mm256_mul_pd(w,_mm256_loadu_pd(x+4)));
                c = _mm256_add_pd(c,_mm256_mul_pd(w,_mm256_loadu_pd(x+8)));
                d = _mm256_add_pd(d,_mm256_mul_pd(w,_mm256_loadu_pd(x+12)));
            }
            a = _mm256_max_pd(_mm256_andnot_pd(sign,a),_mm256_andnot_pd(sign,b));
            c = _mm256_max_pd(_mm256_andnot_pd(sign,c),_mm256_andnot_pd(sign,d));
            largest = _mm256_max_pd(largest,_mm256_max_pd(a,c));
        }
    }
    double lanes[4], peak = 0.0;
    _mm256_storeu_pd(lanes,largest);
    for (int j=0; j<4; ++j) if (lanes[j]>peak) peak=lanes[j];
    for (; i<frames; ++i) {
        for (int phase=0; phase<4; ++phase) {
            for (int ch=0; ch<2; ++ch) {
                double y=0.0;
                for (int k=0; k<21; ++k) y+=padded[2*(i+k)+ch]*poly[phase*21+k];
                if (y>peak) peak=y;
                if (-y>peak) peak=-y;
            }
        }
    }
    return peak;
}

/* Quantize exactly as the WAV writer does. No rounding of the double input
 * until the original float32 conversion. Clipping remains on the PCM rails. */
EXPORT int mix_pcm(const double *x, short *pcm, int n, const double *stem_gain) {
    const __m128 scale = _mm_set1_ps(32768.0f);
    const float rail = stem_gain ? .98f : 1.f;
    const __m128 maximum = _mm_set1_ps(rail), minimum = _mm_set1_ps(-rail);
    const __m256d lr = stem_gain ? _mm256_broadcast_pd((const __m128d*)stem_gain) : _mm256_set1_pd(1.);
    const __m128 limit = _mm_set1_ps(3.402823466e+38F);
    const __m128 sign = _mm_set1_ps(-0.f);
    __m128 valid = _mm_castsi128_ps(_mm_set1_epi32(-1));
    int i = 0;
    for (; i+8<=n; i+=8) {
        __m256d left = _mm256_loadu_pd(x+i), right = _mm256_loadu_pd(x+i+4);
        /* Only wet stems get the pan/gain step and the 0.98 rail. Float
         * conversion is monotonic so clipping to the converted rails is exact. */
        if (stem_gain) {
            left = _mm256_mul_pd(left,lr);
            right = _mm256_mul_pd(right,lr);
        }
        __m128 a = _mm256_cvtpd_ps(left);
        __m128 b = _mm256_cvtpd_ps(right);
        valid = _mm_and_ps(valid,_mm_cmple_ps(_mm_andnot_ps(sign,a),limit));
        valid = _mm_and_ps(valid,_mm_cmple_ps(_mm_andnot_ps(sign,b),limit));
        a = _mm_max_ps(minimum,_mm_min_ps(maximum,a));
        b = _mm_max_ps(minimum,_mm_min_ps(maximum,b));
        __m128i u = _mm_cvttps_epi32(_mm_floor_ps(_mm_mul_ps(a,scale)));
        __m128i v = _mm_cvttps_epi32(_mm_floor_ps(_mm_mul_ps(b,scale)));
        _mm_storeu_si128((__m128i*)(pcm+i),_mm_packs_epi32(u,v));
    }
    for (; i<n; ++i) {
        float f=(float)(stem_gain ? x[i]*stem_gain[i&1] : x[i]);
        if (!(f>=-3.402823466e+38F && f<=3.402823466e+38F)) return 0;
        int q=_mm_cvttss_si32(_mm_floor_ss(_mm_setzero_ps(),_mm_set_ss(32768.f * (f<-rail?-rail:f>rail?rail:f))));
        pcm[i]=(short)(q>32767 ? 32767 : q);
    }
    return _mm_movemask_ps(valid)==15;
}

/* G1 diagnostics in channel order, including strict non-finite detection. */
EXPORT int mix_levels(const double *x, int frames, double *out) {
    const __m128d sign = _mm_set1_pd(-0.);
    const __m128d limit = _mm_set1_pd(0.999);
    const __m128d finite = _mm_set1_pd(1.7976931348623157e308);
    __m128d sum=_mm_setzero_pd(), peak=sum, bad=sum;
    int count=0;
    for (int i=0; i<frames; ++i) {
        __m128d v=_mm_loadu_pd(x+2*i);
        __m128d a=_mm_andnot_pd(sign,v);
        sum=_mm_add_pd(sum,v);
        peak=_mm_max_pd(peak,a);
        bad=_mm_or_pd(bad,_mm_cmpnle_pd(a,finite));
        int mask=_mm_movemask_pd(_mm_cmpge_pd(a,limit));
        count+=(mask&1)+(mask>>1);
    }
    _mm_storeu_pd(out,sum);
    _mm_storeu_pd(out+2,peak);
    return _mm_movemask_pd(bad)?-1:count;
}

/* Scale in place. Python evaluates its original tanh once on these indices. */
EXPORT int mix_drive(double *x, int n, double gain, int *indices) {
    const __m256d g=_mm256_set1_pd(gain);
    const __m256d knee=_mm256_set1_pd(.65);
    const __m256d sign=_mm256_set1_pd(-0.);
    int count=0, i=0;
    for (; i+4<=n; i+=4) {
        __m256d v=_mm256_mul_pd(_mm256_loadu_pd(x+i),g);
        _mm256_storeu_pd(x+i,v);
        int mask=_mm256_movemask_pd(_mm256_cmp_pd(_mm256_andnot_pd(sign,v),knee,_CMP_GT_OQ));
        if (!mask) continue;
        for (int j=0; j<4; ++j) if (mask&(1<<j)) indices[count++]=i+j;
    }
    for (; i<n; ++i) {
        x[i]*=gain;
        if (x[i]>.65 || x[i]<-.65) indices[count++]=i;
    }
    return count;
}

/* Two cascaded K-weighting sections in one pass. Emit one power per
 * stereo frame so the Python BS.1770 gate still owns windowing and gating. */
EXPORT void mix_energy(const double *src, double *energy, int frames, const double *c) {
    __m128d a=_mm_setzero_pd(), b=a, d=a, e=a;
    for (int i=0; i<frames; ++i) {
        __m128d x=_mm_loadu_pd(src+2*i);
        __m128d mid=_mm_add_pd(a,_mm_mul_pd(x,_mm_set1_pd(c[0])));
        a=_mm_add_pd(b,_mm_sub_pd(_mm_mul_pd(x,_mm_set1_pd(c[1])),_mm_mul_pd(mid,_mm_set1_pd(c[4]))));
        b=_mm_sub_pd(_mm_mul_pd(x,_mm_set1_pd(c[2])),_mm_mul_pd(mid,_mm_set1_pd(c[5])));
        __m128d y=_mm_add_pd(d,_mm_mul_pd(mid,_mm_set1_pd(c[6])));
        d=_mm_add_pd(e,_mm_sub_pd(_mm_mul_pd(mid,_mm_set1_pd(c[7])),_mm_mul_pd(y,_mm_set1_pd(c[10]))));
        e=_mm_sub_pd(_mm_mul_pd(mid,_mm_set1_pd(c[8])),_mm_mul_pd(y,_mm_set1_pd(c[11])));
        __m128d p=_mm_mul_pd(y,y);
        energy[i]=_mm_cvtsd_f64(_mm_add_sd(p,_mm_unpackhi_pd(p,p)));
    }
}

/* Exact sum of squares for PCM16. At most 2^23 terms of 2^30,
 * so integer-scaled partial sums fit in the 53-bit double significand. */
EXPORT int mix_pcm_stats(const double *x, int n, double *out) {
    if (n>8388608 || n%2) return 0;
    __m128d peak=_mm_setzero_pd(), sum=peak, invalid=peak;
    const __m128d scale=_mm_set1_pd(32768.), sign=_mm_set1_pd(-0.);
    for (int i=0; i<n; i+=2) {
        __m128d v=_mm_loadu_pd(x+i);
        __m128d q=_mm_mul_pd(v,scale);
        invalid=_mm_or_pd(invalid,_mm_cmpneq_pd(q,_mm_floor_pd(q)));
        peak=_mm_max_pd(peak,_mm_andnot_pd(sign,v));
        sum=_mm_add_pd(sum,_mm_mul_pd(v,v));
    }
    if (_mm_movemask_pd(invalid) || _mm_movemask_pd(_mm_cmpgt_pd(peak,_mm_set1_pd(1.)))) return 0;
    out[0]=_mm_cvtsd_f64(_mm_add_sd(sum,_mm_unpackhi_pd(sum,sum))) / n;
    out[1]=_mm_cvtsd_f64(_mm_max_sd(peak,_mm_unpackhi_pd(peak,peak)));
    return 1;
}
