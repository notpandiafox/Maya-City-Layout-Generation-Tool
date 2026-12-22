// citylayout_cli, test tooling: one city per line of JSON on stdin, one answer per line out.
#include <iostream>
#include <string>

#include "citylayout.hpp"

int main() {
    std::string line;
    while (std::getline(std::cin, line)) {
        try {
            citylayout::generate();
        } catch (const citylayout::LayoutError& error) {
            std::cout << "{\"error\": \"" << error.what() << "\"}\n";
        }
    }
}
