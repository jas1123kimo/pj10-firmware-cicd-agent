#include <iostream>

// Host-side model: return bytes transferred, or 0 if the request is rejected.
constexpr int kMaxBytes = 4096;
int transfer(int bytes) {
    return bytes > 0 && bytes <= kMaxBytes ? bytes : 0;
}

int main() {
    int bytes;
    while (std::cin >> bytes) {
        std::cout << transfer(bytes) << '\n';
    }
    return std::cin.eof() ? 0 : 1;
}
